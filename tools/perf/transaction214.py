#!/usr/bin/env python3
"""Measure a checked bounded DUR3 workload using only the public CLI."""
import argparse
import json
from pathlib import Path
import platform
import re
import struct
import subprocess
import tempfile

from bench import ROOT, digest, execute, measurement, meta_tool, safe_env


SCHEMA = 'dur-perf-dur3-workload/1'
PROFILE = 'dur3-transaction-v1'
SOURCE = b'''int main(mut int balance, mut int remaining, int amount) {
    while (remaining) {
        balance = balance + amount;
        remaining = remaining - 1;
    }
    return balance;
}
'''
ITERATIONS = 20_000
BEFORE = (100, ITERATIONS, 3)
AFTER = (100 + 3 * ITERATIONS, 0, 3)
# Eleven instructions per taken iteration, two for the final condition,
# and the final load/return. For the one-short case return is instruction 12.
FUEL = 11 * ITERATIONS + 4
COMMIT = {'profile': PROFILE, 'outcome': 'committed', 'value': AFTER[0], 'fuel_used': FUEL}
ROLLBACK = {'profile': PROFILE, 'outcome': 'rolled_back', 'trap': 1, 'pc': 12,
            'offset': 92, 'fuel_used': FUEL - 1}


def snapshot(slots):
    return struct.pack('<4sI3q', b'D3S1', 3, *slots)


def same_bytes(path, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != len(expected):
        return False
    return path.read_bytes() == expected


def validate(stdout, expected, before, after):
    def unique(pairs):
        ob = dict(pairs)
        if len(ob) != len(pairs):
            raise ValueError('duplicate transaction receipt field')
        return ob

    receipt = json.loads(stdout, object_pairs_hook=unique)
    if type(receipt) is not dict or receipt.keys() != expected.keys() or any(
        type(receipt[k]) is not type(v) or receipt[k] != v for k, v in expected.items()
    ):
        raise ValueError(f'unexpected transaction receipt: {receipt!r}')
    if not same_bytes(before, snapshot(BEFORE)):
        raise ValueError('input snapshot changed')
    if expected['outcome'] == 'committed':
        if not same_bytes(after, snapshot(AFTER)):
            raise ValueError('wrong published snapshot')
    elif after.is_symlink() or after.exists():
        raise ValueError('rollback published an output snapshot')


def run(dur, samples, commit=None):
    if not 3 <= samples <= 101:
        raise ValueError('samples must be in [3, 101]')
    if commit is not None and not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('--compiler-commit requires an exact, lowercase 40-hex commit')
    dur = dur.resolve(strict=True)
    env = safe_env()
    version, _ = execute([dur, '--suite-version'], ROOT, env)
    times = {key: [] for key in ('dur3.source_to_bytecode', 'dur3.replay_commit',
                                 'dur3.replay_rollback_before_return')}
    with tempfile.TemporaryDirectory(prefix='dur-perf-dur3-') as tmp:
        wd = Path(tmp)
        src, before = wd / 'bench.dur', wd / 'before.d3s'
        src.write_bytes(SOURCE)
        # Exercise the shipped state producer, then check against independent wire bytes.
        execute([dur, 'make-dur3-state', before, *BEFORE], wd, env)
        if not same_bytes(before, snapshot(BEFORE)):
            raise ValueError('compiler produced noncanonical input snapshot')
        bytecode_hash = None
        for index in range(samples):
            code = wd / f'{index}.durb'
            _, elapsed = execute([dur, 'build-transaction', src, code], wd, env, timeout=15)
            if code.is_symlink() or not code.is_file() or not 8 < code.stat().st_size <= 100_000:
                raise ValueError('build did not produce bounded bytecode')
            current_hash = digest(code)
            if bytecode_hash is not None and current_hash != bytecode_hash:
                raise ValueError('repeated transaction builds emitted different bytecode')
            bytecode_hash = current_hash
            times['dur3.source_to_bytecode'].append(elapsed)
            phases = [('dur3.replay_commit', COMMIT, FUEL),
                      ('dur3.replay_rollback_before_return', ROLLBACK, FUEL - 1)]
            for label, expected, budget in phases if index % 2 == 0 else reversed(phases):
                output = wd / f"{index}-{expected['outcome']}.d3s"
                stdout, elapsed = execute([dur, 'run-dur3-v1', code, before, output, '--fuel', budget],
                                          wd, env, timeout=15)
                validate(stdout, expected, before, output)
                times[label].append(elapsed)
        return {
            'schema': SCHEMA, 'profile': PROFILE, 'samples': samples,
            'suite_git_commit': meta_tool(['git', 'rev-parse', 'HEAD'], env),
            'reported_compiler_commit': commit, 'suite_sha256': digest(Path(__file__)),
            'compiler_sha256': digest(dur), 'compiler_version': version,
            'source_sha256': digest(src), 'bytecode_sha256': bytecode_hash,
            'before_sha256': digest(before),
            'iterations': ITERATIONS, 'commit_fuel': FUEL, 'rollback_fuel': FUEL - 1,
            'machine': {'system': platform.system(), 'architecture': platform.machine(),
                        'release': platform.release(), 'python': platform.python_version()},
            'timings': {name: measurement(vals) for name, vals in times.items()},
            'method': 'Warm-host wall time per CLI process, p95 nearest rank. Includes '
                      'process startup, verification and file I/O; commit includes snapshot sync. '
                      'Checks after execution are untimed. Not VM-only throughput or a fixed-runner budget.',
            'stable_release_verified': False,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dur', required=True, type=Path)
    parser.add_argument('--samples', type=int, default=21)
    parser.add_argument('--compiler-commit', help='operator-reported Git SHA of the built compiler')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run(args.dur, args.samples, args.compiler_commit)
        with args.output.open('x', encoding='utf-8') as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write('\n')
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f'transaction benchmark failed: {error}\n')
    for name, result in report['timings'].items():
        print(f'{name}: median {result["median_ms"]:.3f} ms, p95 {result["p95_ms"]:.3f} ms')


if __name__ == '__main__':
    main()
