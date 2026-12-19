#!/usr/bin/env python3
"""Compare reviewed p95 observations for the dedicated DUR scoped-edit workload.

Exit 0: within budget; 1: a measured metric regressed; 2: invalid evidence.
This never approves releases or verifies an operator's physical runner.
"""

import argparse
import json
from pathlib import Path
import re
import sys

from bench import digest, measurement
import edit_workload215 as edits
from release_compare214 import (amount, binary_identity, fields, need, nonempty,
                                positive, read_document, sha)


POLICY = 'dur-perf-scoped-edit-policy/1'
REPORT = 'dur-perf-scoped-edit-regression/1'
METRICS = frozenset(f'timing.{label}.p95_ms' for label in edits.LABELS)
ALLOWED_CONTEXT = {'local', 'github-self-hosted'}
MAX_SAMPLE_MS = 60_000
MACHINE_KEYS = {'system', 'release', 'architecture', 'processor', 'logical_cpus', 'rustc', 'python'}


def approved_hex(value, digits):
    return sha(value, digits) and value != '0' * digits


def version(value):
    return type(value) is str and bool(re.fullmatch(r'DUR Next \S{1,64}', value))


def runner_name(value):
    return type(value) is str and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', value))


def regular_document(path):
    need(not path.is_symlink(), f'{path.name}: refusing symbolic link')
    return read_document(path)


def validate_policy(policy):
    fields(policy, {'schema', 'runner_id', 'runner_context', 'baseline_commit',
                    'baseline_version', 'baseline_report_sha256', 'budgets'}, 'policy')
    need(policy['schema'] == POLICY and runner_name(policy['runner_id'])
         and policy['runner_context'] in ALLOWED_CONTEXT,
         'policy must explicitly identify an operator-approved dedicated runner')
    need(approved_hex(policy['baseline_commit'], 40) and version(policy['baseline_version'])
         and approved_hex(policy['baseline_report_sha256'], 64),
         'policy must pin the reviewed baseline commit, version and raw report digest')
    fields(policy['budgets'], METRICS, 'policy budgets')
    for key, budget in policy['budgets'].items():
        fields(budget, {'max_percent', 'floor_ms'}, key)
        need(amount(budget['max_percent'], 1000) and amount(budget['floor_ms'], MAX_SAMPLE_MS),
             f'{key}: independently approved numeric budget required')


def exact_structure(actual, expected):
    # JSON's bool/int and int/float equality is looser than a schema contract.
    return json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(
        expected, sort_keys=True, allow_nan=False)


def checked_metrics(report, policy, selected_commit, selected_version, binary, harness):
    fields(report, {'schema', 'samples', 'runner_id', 'runner_context', 'compiler', 'suite',
                    'machine', 'corpus', 'observations', 'timings', 'method',
                    'stable_release_verified'}, 'measurement')
    need(report['schema'] == edits.SCHEMA and report['method'] == edits.METHOD
         and report['stable_release_verified'] is False,
         'unsupported measurements or an invalid stable claim')
    need(report['runner_id'] == policy['runner_id']
         and report['runner_context'] == policy['runner_context'], 'runner declaration differs from policy')
    fields(report['observations'], {'native_oracle_passed', 'stale_consumer_rejected'}, 'observations')
    need(all(x is True for x in report['observations'].values()),
         'native and stale-consumer oracles must both pass')
    compiler = report['compiler']
    fields(compiler, {'sha256', 'size_bytes', 'operator_reported_commit', 'version'}, 'compiler identity')
    need(approved_hex(compiler['sha256'], 64) and positive(compiler['size_bytes'])
         and approved_hex(selected_commit, 40) and version(selected_version)
         and compiler['operator_reported_commit'] == selected_commit
         and compiler['version'] == selected_version,
         'report differs from the independently selected compiler commit or version')
    need(not binary.is_symlink(), 'refusing symbolic link for a reviewed executable')
    exe_sha, exe_size = binary_identity(binary)
    need(exe_sha == compiler['sha256'] and exe_size == compiler['size_bytes'],
         'recorded compiler identity differs from the supplied executable bytes')
    suite = report['suite']
    fields(suite, {'git_head', 'script_sha256', 'bench_helper_sha256'}, 'workload provenance')
    need(approved_hex(suite['git_head'], 40)
         and {k: suite[k] for k in harness} == harness,
         'measurement was not made with the trusted workload and timing helper')
    machine = report['machine']
    fields(machine, MACHINE_KEYS, 'machine metadata')
    need(machine['system'] in ('Linux', 'Darwin', 'Windows')
         and all(nonempty(machine[key]) for key in ('release', 'architecture', 'rustc', 'python'))
         and (machine['processor'] is None or nonempty(machine['processor']))
         and type(machine['logical_cpus']) is int and 0 < machine['logical_cpus'] <= 65_536,
         'missing or invalid host and Rust environment')
    corpus = report['corpus']
    need(type(corpus) is dict, 'expected fixture metadata')
    width = corpus.get('worker_modules')
    revisions, expected = edits.make_corpus(width)
    need(exact_structure(corpus, edits.corpus_metadata(width, revisions, expected)),
         'fixture inventory, edits or oracle values differ from the deterministic corpus')
    count = report['samples']
    need(type(count) is int and 20 <= count <= 101, 'require 20..101 measurements per scenario')
    fields(report['timings'], frozenset(edits.LABELS), 'timing scenarios')
    values = {}
    for key, observed in report['timings'].items():
        fields(observed, {'samples_ms', 'median_ms', 'p95_ms'}, key)
        raw = observed['samples_ms']
        need(type(raw) is list and len(raw) == count
             and all(amount(ms, MAX_SAMPLE_MS) and ms > 0 for ms in raw), f'{key}: invalid sample array')
        computed = measurement(raw)
        for stat in ('median_ms', 'p95_ms'):
            need(amount(observed[stat], MAX_SAMPLE_MS) and observed[stat] == computed[stat],
                 f'{key}: {stat} disagrees with raw samples')
        values[f'timing.{key}.p95_ms'] = computed['p95_ms']
    return values


def compare(args):
    policy, policy_sha = regular_document(args.policy)
    need(approved_hex(args.approved_policy_sha256, 64) and policy_sha == args.approved_policy_sha256,
         'policy differs from the independently approved raw document digest')
    validate_policy(policy)
    baseline, baseline_sha = regular_document(args.baseline)
    candidate, candidate_sha = regular_document(args.candidate)
    need(baseline_sha == policy['baseline_report_sha256'] and candidate_sha != baseline_sha,
         'baseline is not the approved report or comparison inputs are identical')
    need(args.candidate_commit != policy['baseline_commit'], 'candidate must select another Git commit')
    suite = Path(__file__).resolve().parent
    harness = {'script_sha256': digest(suite / 'edit_workload215.py'),
               'bench_helper_sha256': digest(suite / 'bench.py')}
    old = checked_metrics(baseline, policy, policy['baseline_commit'], policy['baseline_version'],
                          args.baseline_binary, harness)
    new = checked_metrics(candidate, policy, args.candidate_commit, args.candidate_version,
                          args.candidate_binary, harness)
    for key in ('machine', 'suite', 'corpus', 'samples'):
        need(exact_structure(baseline[key], candidate[key]), f'incompatible measurements: {key}')
    results = {}
    for key in sorted(METRICS):
        budget = policy['budgets'][key]
        limit = old[key] + max(budget['floor_ms'], old[key] * (budget['max_percent'] / 100))
        results[key] = {'baseline_ms': old[key], 'candidate_ms': new[key], 'limit_ms': limit,
                        'within_budget': new[key] <= limit}
    return {'schema': REPORT, 'valid': True, 'stable_release_verified': False,
            'within_budget': all(row['within_budget'] for row in results.values()),
            'policy_sha256': policy_sha, 'baseline_report_sha256': baseline_sha,
            'candidate_report_sha256': candidate_sha,
            'runner_id': policy['runner_id'], 'runner_context': policy['runner_context'],
            'samples': baseline['samples'], 'baseline_compiler': baseline['compiler'],
            'candidate_compiler': candidate['compiler'], 'metrics': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--policy', required=True, type=Path)
    parser.add_argument('--approved-policy-sha256', required=True,
                        help='raw policy digest previously selected in independent review')
    parser.add_argument('--baseline-binary', required=True, type=Path)
    parser.add_argument('--candidate-binary', required=True, type=Path)
    parser.add_argument('--candidate-commit', required=True)
    parser.add_argument('--candidate-version', required=True)
    args = parser.parse_args()
    try:
        report = compare(args)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        print(json.dumps({'schema': REPORT, 'valid': False, 'within_budget': False,
                          'stable_release_verified': False, 'error': str(error)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report['within_budget'] else 1


if __name__ == '__main__':
    sys.exit(main())
