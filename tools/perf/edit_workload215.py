#!/usr/bin/env python3
"""Measure four real, toolchain-free checks of a bounded scoped DUR project."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import time

from bench import ROOT, SUFFIX, digest, execute, measurement, meta_tool, safe_env


SCHEMA = 'dur-perf-scoped-edit-observation/2'
METHOD = ('Warm-host elapsed wall time of a fresh check-json process, p95 nearest rank. '
          'Includes startup, loading, checking and JSON output; edits and native oracle untimed. '
          'No Rust or Cargo in measured PATH. No claims about incremental reuse, '
          'cold caches, fixed-runner regression thresholds, or release eligibility.')
FUNCTIONS_PER_MODULE = 32
DEFAULT_MODULES = 24
LABELS = ('initial', 'unchanged', 'local_body_edit', 'signature_and_consumer_edit')
PROVIDER = 'settings.dur'
ENTRY = 'main.dur'
ACCEPTED = {'ok': True, 'diagnostic': None}


def make_corpus(width):
    """Three revisions; the body patch touches one file, the signature patch two."""
    if type(width) is not int or not 4 <= width <= 32:
        raise ValueError('modules must be in [4, 32]')
    files = {'common.dur': b'module common;\npub int bump(int n) { return n + 4; }\n'}
    main = ['module app scoped;', 'import settings;']
    entry_sum = ['int main() {', '    mut int total = 0;']
    oracle = 0
    for m in range(width):
        name = f'worker_{m:02}'
        main.append(f'import {name};')
        entry_sum.append(f'    total += {name}.score();')
        module = [f'module {name};', 'import common;']
        score = ['pub int score() {', '    mut int total = 0;']
        for n in range(FUNCTIONS_PER_MODULE):
            seed = 3 * m + n
            adjustment = m + n
            function = f'cell_{n:02}'
            module += [
                f'int {function}(int seed) {{',
                '    mut int value = common.bump(seed);',
                f'    value += {adjustment};',
                '    value *= 2;',
                '    value -= 3;',
                '    if (value % 3 == 0) {',
                '        value += 1;',
                '    }',
                '    return value;',
                '}',
            ]
            score.append(f'    total += {function}({seed});')
            # Independent integer oracle. The algebra is equivalent to
            # 2*((3*m+n)+4+(m+n))-3 and never approaches an arithmetic limit.
            value = 8 * m + 4 * n + 5
            oracle += value + (value % 3 == 0)
        files[f'{name}.dur'] = ('\n'.join(module + score + ['    return total;', '}']) + '\n').encode('ascii')
    entry = '\n'.join(main + entry_sum) + '\n    return settings.bias(total);\n}\n'
    files[ENTRY] = entry.encode('ascii')
    files[PROVIDER] = b'module settings;\npub int bias(int n) { return n + 1; }\n'
    body = {**files, PROVIDER: b'module settings;\npub int bias(int n) { return n + 2; }\n'}
    signature = {**body,
                 PROVIDER: b'module settings;\npub int bias(int n, int delta) { return n + delta; }\n',
                 ENTRY: entry.replace('settings.bias(total)', 'settings.bias(total, 3)').encode('ascii')}
    return (files, body, signature), (oracle + 1, oracle + 2, oracle + 3)


def changed(before, after):
    return [name for name in sorted(after) if before.get(name) != after[name]]


def write_revision(directory, revision, previous):
    if previous.keys() - revision.keys():
        raise ValueError('edits cannot remove files')
    for name in changed(previous, revision):
        path = directory / name
        if name in previous and path.read_bytes() != previous[name]:
            raise ValueError(f'predecessor changed: {name}')
        path.write_bytes(revision[name])


def contents(revision):
    return {name: hashlib.sha256(body).hexdigest() for name, body in sorted(revision.items())}


def verify_revision(directory, revision):
    for name, body in revision.items():
        p = directory / name
        if p.is_symlink() or p.read_bytes() != body:
            raise ValueError(f'compiled fixture changed: {name}')


def no_toolchain(empty, env):
    inherited = {'PATH', 'CARGO_HOME', 'RUSTUP_HOME', 'CARGO', 'RUSTC',
                 'RUSTDOC', 'RUSTC_WRAPPER', 'RUSTC_WORKSPACE_WRAPPER'}
    return {**{k: v for k, v in env.items() if k.upper() not in inherited},
            'PATH': str(empty), 'CARGO': str(empty / 'cargo'),
            'RUSTC': str(empty / 'rustc'), 'CARGO_HOME': str(empty / 'cargo-home'),
            'RUSTUP_HOME': str(empty / 'rustup-home')}


def unique(pairs):
    ob = dict(pairs)
    if len(ob) != len(pairs):
        raise ValueError('duplicate check-json field')
    return ob


def check_elapsed(compiler, cwd, env, *, stale=False):
    start = time.perf_counter_ns()
    result = subprocess.run([compiler, 'check-json', ENTRY], cwd=cwd, env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    report = json.loads(result.stdout, object_pairs_hook=unique)
    if result.stderr:
        raise RuntimeError(f'unexpected check-json stderr: {result.stderr[-1200:]!r}')
    if stale:
        diagnostic = report.get('diagnostic') if isinstance(report, dict) else None
        if (result.returncode != 1 or not isinstance(diagnostic, dict)
                or report.get('ok') is not False or diagnostic.get('stage') != 'type'
                or 'wrong number of arguments' not in diagnostic.get('message', '')
                or 'expected 2, found 1' not in diagnostic.get('message', '')):
            raise RuntimeError(f'prepared stale consumer did not fail type checking: {report!r}')
    elif (result.returncode != 0 or report != ACCEPTED
          or report.get('ok') is not True):
        raise RuntimeError(f'expected accepted fixture, exit {result.returncode}: {report!r}')
    return elapsed


def corpus_metadata(modules, revisions, expected):
    return {'worker_modules': modules, 'functions_per_worker': FUNCTIONS_PER_MODULE,
            'files': len(revisions[0]),
            'initial_lines': sum(body.count(b'\n') for body in revisions[0].values()),
            'initial_bytes': sum(map(len, revisions[0].values())),
            'revisions': {label: {'files_sha256': contents(revision),
                                  'changed_paths': changed(previous, revision),
                                  'expected_stdout': f'{answer}\n'}
                          for label, revision, previous, answer in zip(
                              (LABELS[0], *LABELS[2:]), revisions, ({}, *revisions[:2]), expected)}}


def runner_context(environ):
    if environ.get('GITHUB_ACTIONS') == 'true':
        if environ.get('RUNNER_ENVIRONMENT') == 'self-hosted':
            return 'github-self-hosted'
        if environ.get('RUNNER_ENVIRONMENT') == 'github-hosted':
            return 'github-hosted'
        return 'unknown-ci'
    if environ.get('CI'):
        return 'unknown-ci'
    return 'local'


def run(compiler, samples, modules, commit=None, runner_id=None):
    if type(samples) is not int or not 3 <= samples <= 101:
        raise ValueError('samples must be in [3, 101]')
    if commit is not None and not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('--compiler-commit requires an exact, lowercase 40-hex commit')
    revisions, expected = make_corpus(modules)
    compiler = compiler.resolve(strict=True)
    identity = {'sha256': digest(compiler), 'size_bytes': compiler.stat().st_size,
                'operator_reported_commit': commit}
    env = safe_env()
    events = {label: [] for label in LABELS}
    with tempfile.TemporaryDirectory(prefix='dur-perf-edits215-') as name:
        base = Path(name)
        copied = base / ('measured-dur-next' + SUFFIX)
        shutil.copy2(compiler, copied)
        if digest(copied) != identity['sha256'] or copied.stat().st_size != identity['size_bytes']:
            raise ValueError('compiler changed while copying the measured binary')
        version, _ = execute([copied, '--version'], base, env)
        if not re.fullmatch(r'DUR Next \S+', version):
            raise ValueError('expected a DUR Next compiler')
        identity['version'] = version
        empty = base / 'empty-tool-path'
        empty.mkdir()
        isolated_env = no_toolchain(empty, env)
        # One native oracle per revision, separate from the timed processes.
        # It executes every generated function, not merely the changed provider.
        for index, (revision, answer) in enumerate(zip(revisions, expected)):
            wd = base / f'native-oracle-{index}'
            wd.mkdir()
            write_revision(wd, revision, {})
            verify_revision(wd, revision)
            output = wd / ('native' + SUFFIX)
            execute([copied, 'build', ENTRY, output], wd, env, '')
            if output.is_symlink() or not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError('native oracle did not build a regular executable')
            execute([output], wd, env, str(answer))
            verify_revision(wd, revision)
        wd = base / 'stale-consumer-oracle'
        wd.mkdir()
        stale_revision = {**revisions[2], ENTRY: revisions[0][ENTRY]}
        write_revision(wd, stale_revision, {})
        check_elapsed(copied, wd, isolated_env, stale=True)
        for sample in range(samples):
            wd = base / f'sample-{sample}'
            wd.mkdir()
            previous = {}
            for label, revision in zip(LABELS, (revisions[0], *revisions)):
                write_revision(wd, revision, previous)
                events[label].append(check_elapsed(copied, wd, isolated_env))
                verify_revision(wd, revision)
                previous = revision
        if digest(copied) != identity['sha256'] or copied.stat().st_size != identity['size_bytes']:
            raise ValueError('measured binary changed')
    return {
        'schema': SCHEMA, 'samples': samples, 'runner_id': runner_id, 'compiler': identity,
        'suite': {'git_head': meta_tool(['git', 'rev-parse', 'HEAD'], env),
                  'script_sha256': digest(Path(__file__)),
                  'bench_helper_sha256': digest(Path(__file__).with_name('bench.py'))},
        'machine': {'system': platform.system(), 'release': platform.release(),
                    'architecture': platform.machine(), 'processor': platform.processor() or None,
                    'logical_cpus': os.cpu_count(), 'python': platform.python_version(),
                    'rustc': meta_tool(['rustc', '-vV'], env)},
        'runner_context': runner_context(os.environ),
        'corpus': corpus_metadata(modules, revisions, expected),
        'observations': {'native_oracle_passed': True, 'stale_consumer_rejected': True},
        'timings': {label: measurement(samples_ms) for label, samples_ms in events.items()},
        'method': METHOD,
        'stable_release_verified': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', required=True, type=Path)
    parser.add_argument('--samples', type=int, default=21)
    parser.add_argument('--modules', type=int, default=DEFAULT_MODULES,
                        help='number of deterministic worker modules (4..32)')
    parser.add_argument('--compiler-commit', help='operator-reported exact source commit, not provenance')
    parser.add_argument('--runner-id', help='operator declaration of a fixed dedicated runner; omit on shared hosts')
    parser.add_argument('--output', type=Path, required=True, help='new report file, never overwritten')
    args = parser.parse_args()
    try:
        report = run(args.compiler, args.samples, args.modules, args.compiler_commit, args.runner_id)
        with args.output.open('x', encoding='utf-8') as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write('\n')
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f'edit benchmark failed: {error}\n')
    print(f'{report["compiler"]["version"]}: {report["corpus"]["initial_lines"]} source lines in '
          f'{report["corpus"]["files"]} files; {args.samples} samples per scenario')
    for label, result in report['timings'].items():
        print(f'{label}: median {result["median_ms"]:.3f} ms, p95 {result["p95_ms"]:.3f} ms')


if __name__ == '__main__':
    main()
