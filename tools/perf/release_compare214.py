#!/usr/bin/env python3
"""Compare reviewed performance inputs for the measured DUR 2.1.4 CLI subset.

Exit 0: within budget; 1: a measured metric regressed; 2: invalid evidence.
This never marks a stable release gate verified.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

from bench import SCHEMA, measurement


POLICY = 'dur-perf-policy/1'
REPORT = 'dur-perf-release-subset/1'
MAX_DOCUMENT = 512 * 1024
MAX_COMPILER = 128 * 1024 * 1024
SCENARIOS = frozenset((
    'ownership.check_fresh_workspace',
    'ledger.check_fresh_workspace',
    'ledger.check_unchanged',
    'ledger.build_fresh_output',
    'ledger.native_process_start_to_exit',
    'modules.check_initial',
    'modules.check_local_body_edit',
    'modules.check_signature_and_consumer_edit',
))
COMPILER_BYTES = 'size.compiler_bytes'
NATIVE_BYTES = 'size.ledger_executable_max_bytes'
PEAK_RSS = 'memory.ledger_check_max_rss_kib'
METRICS = frozenset('timing.' + scenario + '.p95_ms' for scenario in SCENARIOS) | {
    COMPILER_BYTES, NATIVE_BYTES, PEAK_RSS,
}
MACHINE_KEYS = frozenset((
    'system', 'release', 'architecture', 'processor', 'logical_cpus', 'rustc',
    'python', 'gnu_time', 'gnu_time_sha256',
))


def need(condition, message):
    if not condition:
        raise ValueError(message)


def fields(value, names, context):
    need(type(value) is dict and value.keys() == names, f'{context}: unexpected fields')


def sha(value, digits):
    return type(value) is str and bool(re.fullmatch(r'[0-9a-f]{%d}' % digits, value))


def nonempty(value):
    return type(value) is str and 0 < len(value) <= 8192 and bool(value.strip())


def positive(value):
    return type(value) is int and 0 < value <= MAX_COMPILER


def amount(value, limit):
    return type(value) in (int, float) and 0 <= value <= limit and math.isfinite(value)


def hash_bytes(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, 'duplicate JSON field')
        result[key] = value
    return result


def no_constant(_):
    raise ValueError('invalid JSON numeric constant')


def read_document(path):
    need(path.is_file(), f'{path.name}: expected a regular file')
    with path.open('rb') as stream:
        raw = stream.read(MAX_DOCUMENT + 1)
    need(0 < len(raw) <= MAX_DOCUMENT, f'{path.name}: empty or oversized document')
    doc = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs, parse_constant=no_constant)
    need(type(doc) is dict, f'{path.name}: expected an object')
    return doc, hash_bytes(raw)


def binary_identity(path):
    need(path.is_file(), 'candidate compiler must be a regular file')
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            size += len(chunk)
            need(size <= MAX_COMPILER, 'candidate compiler exceeds size limit')
            digest.update(chunk)
    need(size > 0, 'candidate compiler is empty')
    return digest.hexdigest(), size


def validate_policy(policy):
    fields(policy, {'schema', 'runner_id', 'baseline_commit', 'baseline_report_sha256',
                    'budgets'}, 'policy')
    need(policy['schema'] == POLICY, 'unsupported policy schema')
    runner = policy['runner_id']
    need(type(runner) is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}', runner),
         'policy must name an explicitly assigned dedicated runner')
    need(sha(policy['baseline_commit'], 40) and sha(policy['baseline_report_sha256'], 64),
         'policy must pin baseline commit and approved raw report digest')
    fields(policy['budgets'], METRICS, 'policy budgets')
    for key, budget in policy['budgets'].items():
        fields(budget, {'max_percent', 'floor'}, key)
        need(amount(budget['max_percent'], 1000) and amount(budget['floor'], 10 ** 12),
             f'{key}: invalid budget')


def metrics(report, runner):
    need(report.get('schema') == SCHEMA and report.get('runner_id') == runner,
         'report lacks required schema or matching explicit dedicated runner ID')
    for name in ('suite_sha256', 'fixture_sha256', 'compiler_sha256'):
        need(sha(report.get(name), 64), f'invalid report {name}')
    need(sha(report.get('git_commit'), 40) and nonempty(report.get('compiler_version')),
         'report must name exact compiler version and source commit')
    # The benchmark's fallback commit is the suite checkout, not evidence
    # of the origin of a compiler supplied via --compiler.
    need(report.get('compiler_commit_origin') == 'operator-attested',
         'release comparison requires an explicitly attested compiler source commit')
    n = report['samples']
    need(type(n) is int and 20 <= n <= 101, 'require 20..101 samples per timing, size and RSS')
    machine = report['machine']
    fields(machine, MACHINE_KEYS, 'machine metadata')
    need(machine['system'] == 'Linux' and positive(machine['logical_cpus'])
         and all(nonempty(machine[key]) for key in ('release', 'architecture',
                                                    'rustc', 'python', 'gnu_time'))
         and (machine['processor'] is None or nonempty(machine['processor']))
         and 'gnu time' in machine['gnu_time'].lower() and sha(machine['gnu_time_sha256'], 64),
         'require matching Linux toolchain and a real GNU time measurement')
    fields(report['timings'], SCENARIOS, 'timing scenarios')
    values = {}
    for key, stats in report['timings'].items():
        fields(stats, {'samples_ms', 'median_ms', 'p95_ms'}, key)
        series = stats['samples_ms']
        need(type(series) is list and len(series) == n
             and all(amount(ms, 10 ** 8) and ms > 0 for ms in series), f'{key}: invalid samples')
        recalculated = measurement(series)
        for name in ('median_ms', 'p95_ms'):
            need(amount(stats[name], 10 ** 8) and stats[name] == recalculated[name],
                 f'{key}: {name} disagrees with raw samples')
        values['timing.' + key + '.p95_ms'] = recalculated['p95_ms']
    sizes = report['sizes_bytes']
    fields(sizes, {'compiler', 'built_ledger_samples'}, 'executable sizes')
    sizes_out = sizes['built_ledger_samples']
    rss = report['ledger_check_rss_samples_kib_gnu_time']
    need(positive(sizes['compiler']) and type(sizes_out) is list
         and len(sizes_out) == n and all(positive(x) for x in sizes_out),
         'invalid executable-size samples')
    need(type(rss) is list and len(rss) == n and all(positive(x) for x in rss)
         and positive(report['ledger_check_max_rss_kib_gnu_time'])
         and report['ledger_check_max_rss_kib_gnu_time'] == max(rss), 'invalid peak RSS samples')
    return {**values, COMPILER_BYTES: sizes['compiler'], NATIVE_BYTES: max(sizes_out), PEAK_RSS: max(rss)}


def verify(args):
    policy, policy_sha = read_document(args.policy)
    validate_policy(policy)
    baseline, baseline_sha = read_document(args.baseline)
    need(baseline_sha == policy['baseline_report_sha256']
         and baseline.get('git_commit') == policy['baseline_commit'], 'baseline report is not the approved input')
    candidate, candidate_sha = read_document(args.candidate)
    need(baseline_sha != candidate_sha, 'baseline and candidate must be distinct measurement reports')
    need(sha(args.candidate_commit, 40) and candidate.get('git_commit') == args.candidate_commit
         and nonempty(args.candidate_version) and candidate.get('compiler_version') == args.candidate_version,
         'candidate report does not match the independently selected commit and CLI version')
    old = metrics(baseline, policy['runner_id'])
    new = metrics(candidate, policy['runner_id'])
    for key in ('machine', 'suite_sha256', 'fixture_sha256', 'samples'):
        need(baseline[key] == candidate[key], f'baseline and candidate are not comparable: {key}')
    executable_sha, executable_size = binary_identity(args.candidate_binary)
    need(executable_sha == candidate['compiler_sha256'] and executable_size == new[COMPILER_BYTES],
         'candidate report did not measure the supplied executable bytes')
    results = {}
    for key in sorted(METRICS):
        budget = policy['budgets'][key]
        limit = old[key] + max(budget['floor'], old[key] * (budget['max_percent'] / 100))
        results[key] = {'baseline': old[key], 'candidate': new[key], 'limit': limit,
                        'within_budget': new[key] <= limit}
    return {'schema': REPORT, 'valid': True, 'stable_release_verified': False,
            'within_budget': all(row['within_budget'] for row in results.values()),
            'policy_sha256': policy_sha, 'baseline_report_sha256': baseline_sha,
            'candidate_report_sha256': candidate_sha, 'runner_id': policy['runner_id'],
            'baseline_commit': baseline['git_commit'], 'candidate_commit': args.candidate_commit,
            'candidate_compiler_sha256': executable_sha, 'metrics': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--policy', required=True, type=Path)
    parser.add_argument('--candidate-commit', required=True)
    parser.add_argument('--candidate-version', required=True)
    parser.add_argument('--candidate-binary', required=True, type=Path)
    args = parser.parse_args()
    try:
        report = verify(args)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        print(json.dumps({'schema': REPORT, 'valid': False, 'within_budget': False,
                          'stable_release_verified': False, 'error': str(error)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report['within_budget'] else 1


if __name__ == '__main__':
    sys.exit(main())
