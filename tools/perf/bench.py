#!/usr/bin/env python3
"""Measure the real dur-next CLI, never substitute estimates for missing data."""
import argparse
import hashlib
import json
import math
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SUFFIX = '.exe' if os.name == 'nt' else ''
SCHEMA = 'dur-perf/1'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measurement(values):
    if not values or any(not math.isfinite(x) or x < 0 for x in values):
        raise ValueError('invalid timing samples')
    ordered = sorted(values)
    return {'samples_ms': values, 'median_ms': statistics.median(values),
            'p95_ms': ordered[math.ceil(0.95 * len(values)) - 1]}


def execute(args, cwd, env, expect=None, timeout=120):
    start = time.perf_counter_ns()
    p = subprocess.run([str(x) for x in args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, errors='replace', timeout=timeout)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    if p.returncode != 0 or (expect is not None and p.stdout.strip() != expect):
        raise RuntimeError(f'{Path(str(args[0])).name} {args[1:]}: exit {p.returncode}; '
                           f'expected {expect!r}; stdout={p.stdout[-800:]!r}; stderr={p.stderr[-1200:]!r}')
    return p.stdout.strip(), elapsed


def meta_tool(args, env):
    try:
        return execute(args, ROOT, env, timeout=10)[0]
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return None


def safe_env():
    env = os.environ.copy()
    for key in ('DUR_STORAGE_ROOT', 'DUR_NET_ADDR'):
        env.pop(key, None)
    env['CARGO_NET_OFFLINE'] = 'true'
    return env


def gnu_time_tool(requested, env):
    """Use a real GNU time on Linux; never silently replace an explicit tool."""
    if not sys.platform.startswith('linux'):
        if requested is not None:
            raise ValueError('--gnu-time is only supported on Linux')
        return None, None
    clock = Path('/usr/bin/time') if requested is None else requested
    if not clock.is_file() and requested is None:
        return None, None
    clock = clock.resolve(strict=True)
    metadata = meta_tool([clock, '--version'], {**env, 'LC_ALL': 'C'})
    first_line = metadata.splitlines()[0] if metadata else ''
    if 'gnu time' not in first_line.lower():
        if requested is not None:
            raise ValueError('--gnu-time must be an executable GNU time')
        return None, None
    return clock, first_line


def edit_inputs(folder, state):
    opts = [('int answer(int n) { return n + 1; }', 'answer(40)'),
            ('int answer(int n) { return n + 2; }', 'answer(40)'),
            ('int answer(int n, int d) { return n + d; }', 'answer(40, 3)')]
    decl, expr = opts[state]
    root = folder / 'main.dur'
    lib = folder / 'values.dur'
    new = {root: f'import values;\nint main() {{ return {expr}; }}\n',
           lib: f'module values;\n{decl}\n'}
    for path, content in new.items():
        if not path.exists() or path.read_text(encoding='utf-8') != content:
            path.write_text(content, encoding='utf-8')
    return root


def run(compiler, samples, gnu_time=None, compiler_commit=None):
    if not 3 <= samples <= 101:
        raise ValueError('samples must be in [3, 101]')
    if compiler_commit is not None and not re.fullmatch(r'[0-9a-f]{40}', compiler_commit):
        raise ValueError('--compiler-commit requires an exact, lowercase 40-hex commit')
    compiler = compiler.resolve(strict=True)
    env = safe_env()
    clock, clock_version = gnu_time_tool(gnu_time, env)
    rss_samples = []
    ledger = ROOT / 'examples' / 'ledger_batch.dur'
    ownership = ROOT / 'examples' / 'ownership141.dur'
    times = {}
    def record(label, args, wd, expected=None):
        _, elapsed = execute(args, wd, env, expected)
        times.setdefault(label, []).append(elapsed)
    sizes = {'compiler': compiler.stat().st_size, 'built_ledger_samples': []}
    version, _ = execute([compiler, '--version'], ROOT, env)
    with tempfile.TemporaryDirectory(prefix='dur-perf-') as tmp:
        folder = Path(tmp)
        for index in range(samples):
            wd = folder / str(index)
            wd.mkdir()
            src = wd / 'ledger_batch.dur'
            shutil.copyfile(ledger, src)
            owner_src = wd / 'ownership.dur'
            shutil.copyfile(ownership, owner_src)
            record('ownership.check_fresh_workspace', [compiler, 'check', owner_src], wd, 'OK')
            output = wd / ('ledger' + SUFFIX)
            record('ledger.check_fresh_workspace', [compiler, 'check', src], wd, 'OK')
            record('ledger.check_unchanged', [compiler, 'check', src], wd, 'OK')
            record('ledger.build_fresh_output', [compiler, 'build', src, output], wd)
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError('build returned success without an executable')
            sizes['built_ledger_samples'].append(output.stat().st_size)
            record('ledger.native_process_start_to_exit', [output], wd, '910')
            # Prepare the predecessor state before measuring the edit; the edit itself is not timed.
            for state, tag in enumerate(('initial', 'local_body_edit', 'signature_and_consumer_edit')):
                entry = edit_inputs(wd, state)
                record('modules.check_' + tag, [compiler, 'check', entry], wd, 'OK')
                # Validate each edited program's meaning outside the timed interval, at a new path.
                exe = wd / (f'state{state}' + SUFFIX)
                execute([compiler, 'build', entry, exe], wd, env)
                execute([exe], wd, env, str(41 + state))
            # Measure RSS in a distinct process after the timings for this
            # sample; it is not the concurrent process tree's memory.
            if clock is not None:
                peak_file = wd / 'max-rss'
                execute([clock, '-f', '%M', '-o', peak_file, compiler, 'check', src],
                        wd, {**env, 'LC_ALL': 'C'}, 'OK')
                peak = int(peak_file.read_text(encoding='ascii').strip())
                if peak <= 0:
                    raise RuntimeError('GNU time did not report a positive maximum RSS')
                rss_samples.append(peak)
    suite_commit = meta_tool(['git', 'rev-parse', 'HEAD'], env)
    return {'schema': SCHEMA, 'samples': samples, 'git_commit': compiler_commit or suite_commit,
            'suite_git_commit': suite_commit,
            'compiler_commit_origin': 'operator-attested' if compiler_commit else 'benchmark-checkout-head',
            'suite_sha256': digest(Path(__file__)), 'fixture_sha256': hashlib.sha256((digest(ledger) + digest(ownership)).encode('ascii')).hexdigest(), 'compiler_sha256': digest(compiler), 'compiler_version': version,
            'machine': {'system': platform.system(), 'release': platform.release(), 'architecture': platform.machine(),
                        'processor': platform.processor() or None, 'logical_cpus': os.cpu_count(),
                        'rustc': meta_tool(['rustc', '-vV'], env), 'python': platform.python_version(),
                        'gnu_time': clock_version, 'gnu_time_sha256': digest(clock) if clock else None},
            'method': 'Elapsed wall time per fresh CLI process, p95 nearest rank. Host caches not evicted. '
                      'Fresh project/output is not cold hardware. Edited checks do not prove incremental reuse. '
                      'Native time includes process startup. Informational baseline, no regression SLA.',
            'timings': {name: measurement(vals) for name, vals in times.items()}, 'sizes_bytes': sizes,
            'ledger_check_max_rss_kib_gnu_time': max(rss_samples) if rss_samples else None,
            'ledger_check_rss_samples_kib_gnu_time': rss_samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', required=True, type=Path)
    parser.add_argument('--samples', type=int, default=9)
    parser.add_argument('--runner-id', help='stable, nonsecret label for a dedicated fixed machine; omit for hosted CI')
    parser.add_argument('--compiler-commit', help='operator-attested source commit of the supplied compiler (not verified by the benchmark)')
    parser.add_argument('--gnu-time', type=Path, help='explicit GNU time executable for RSS measurements on Linux')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run(args.compiler, args.samples, args.gnu_time, args.compiler_commit)
        report['runner_id'] = args.runner_id
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        parser.exit(1, f'benchmark failed: {e}\n')
    print(f'{report["compiler_version"]}: {args.samples} samples per scenario; {args.output}')
    for name, result in report['timings'].items():
        print(f'{name}: median {result["median_ms"]:.3f} ms, p95 {result["p95_ms"]:.3f} ms')


if __name__ == '__main__':
    main()
