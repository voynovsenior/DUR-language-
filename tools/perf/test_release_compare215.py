"""Contract tests with artificial documents. These are not measurements or review evidence."""

import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import edit_workload215 as edits
from bench import digest, measurement
import release_compare215 as gate


def emit(path, value):
    path.write_text(json.dumps(value, sort_keys=True) + '\n', encoding='utf-8')
    return digest(path)


def synthetic(binary, commit, version):
    revisions, expected = edits.make_corpus(4)
    root = Path(edits.__file__).parent
    return {'schema': edits.SCHEMA, 'runner_id': 'unit-test-only', 'runner_context': 'local',
            'compiler': {'sha256': digest(binary), 'size_bytes': binary.stat().st_size,
                         'operator_reported_commit': commit, 'version': version},
            'suite': {'git_head': '3' * 40, 'script_sha256': digest(root / 'edit_workload215.py'),
                      'bench_helper_sha256': digest(root / 'bench.py')},
            'machine': {'system': 'Linux', 'release': 'unit', 'architecture': 'unit',
                        'processor': None, 'logical_cpus': 8, 'rustc': 'unit', 'python': 'unit'},
            'corpus': edits.corpus_metadata(4, revisions, expected), 'samples': 21,
            'observations': {'native_oracle_passed': True, 'stale_consumer_rejected': True},
            'method': edits.METHOD, 'stable_release_verified': False,
            'timings': {label: measurement([10] * 19 + [12, 14]) for label in edits.LABELS}}


class ReleaseComparatorTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        d = Path(work.name)
        self.args = SimpleNamespace(baseline=d / 'a.json', candidate=d / 'b.json',
                                    policy=d / 'policy.json',
                                    baseline_binary=d / 'a.bin', candidate_binary=d / 'b.bin',
                                    candidate_commit='2' * 40, candidate_version='DUR Next 2.1.5-dev')
        self.args.baseline_binary.write_bytes(b'unit test nonexecutable baseline')
        self.args.candidate_binary.write_bytes(b'unit test nonexecutable candidate')
        self.baseline = synthetic(self.args.baseline_binary, '1' * 40, 'DUR Next 2.1.4-dev')
        self.candidate = synthetic(self.args.candidate_binary, self.args.candidate_commit, self.args.candidate_version)
        self.approve()

    def approve(self):
        first = emit(self.args.baseline, self.baseline)
        emit(self.args.candidate, self.candidate)
        policy = {'schema': gate.POLICY, 'runner_id': self.baseline['runner_id'],
                  'runner_context': self.baseline['runner_context'], 'baseline_commit': '1' * 40,
                  'baseline_version': 'DUR Next 2.1.4-dev', 'baseline_report_sha256': first,
                  'budgets': {key: {'max_percent': 10, 'floor_ms': 1} for key in gate.METRICS}}
        self.args.approved_policy_sha256 = emit(self.args.policy, policy)

    def test_exact_p95_and_real_status_relation(self):
        report = gate.compare(self.args)
        self.assertTrue(report['within_budget'])
        self.assertFalse(report['stable_release_verified'])
        self.assertEqual(len(report['metrics']), 4)
        self.assertEqual(report['metrics']['timing.initial.p95_ms'],
                         {'baseline_ms': 12, 'candidate_ms': 12,
                          'limit_ms': 13.2, 'within_budget': True})
        self.candidate['timings']['initial'] = measurement([10] * 19 + [14, 14])
        emit(self.args.candidate, self.candidate)
        fail = gate.compare(self.args)
        self.assertTrue(fail['valid'])
        self.assertFalse(fail['within_budget'])
        self.assertFalse(fail['stable_release_verified'])

    def test_baseline_policy_and_both_executables_are_bound(self):
        original = self.args.approved_policy_sha256
        self.args.approved_policy_sha256 = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'approved raw document'):
            gate.compare(self.args)
        self.args.approved_policy_sha256 = original
        original_baseline = self.args.baseline.read_bytes()
        self.args.baseline.write_bytes(original_baseline + b' ')
        with self.assertRaisesRegex(ValueError, 'approved report'):
            gate.compare(self.args)
        self.args.baseline.write_bytes(original_baseline)
        for binary in (self.args.baseline_binary, self.args.candidate_binary):
            saved = binary.read_bytes()
            binary.write_bytes(saved + b'.')
            with self.assertRaisesRegex(ValueError, 'supplied executable bytes'):
                gate.compare(self.args)
            binary.write_bytes(saved)

    def test_incomplete_or_incomparable_reports_fail_closed(self):
        variants = [
            ({'samples': 19}, '20..101'),
            ({'runner_context': 'github-hosted'}, 'runner declaration'),
            ({'runner_id': None}, 'runner declaration'),
            ({'observations': {'native_oracle_passed': True, 'stale_consumer_rejected': 1}}, 'oracles'),
            ({'stable_release_verified': True}, 'invalid stable claim'),
            ({'method': 'measured a different operation'}, 'unsupported measurements'),
        ]
        for change, message in variants:
            with self.subTest(change=change):
                emit(self.args.candidate, {**self.candidate, **change})
                with self.assertRaisesRegex(ValueError, message):
                    gate.compare(self.args)
        candidate = copy.deepcopy(self.candidate)
        candidate['corpus']['revisions']['local_body_edit']['changed_paths'] = []
        emit(self.args.candidate, candidate)
        with self.assertRaisesRegex(ValueError, 'deterministic corpus'):
            gate.compare(self.args)
        candidate = copy.deepcopy(self.candidate)
        candidate['suite']['script_sha256'] = 'f' * 64
        emit(self.args.candidate, candidate)
        with self.assertRaisesRegex(ValueError, 'trusted workload'):
            gate.compare(self.args)
        candidate = copy.deepcopy(self.candidate)
        candidate['machine']['architecture'] = 'other runner hardware'
        emit(self.args.candidate, candidate)
        with self.assertRaisesRegex(ValueError, 'incompatible measurements: machine'):
            gate.compare(self.args)

    def test_samples_must_be_bounded_and_statistics_recomputed(self):
        for bad in (0, 60_001, True, float('nan'), 1):
            candidate = copy.deepcopy(self.candidate)
            if bad == 1 and not isinstance(bad, bool):
                candidate['timings']['initial']['p95_ms'] = 1
            else:
                candidate['timings']['initial']['samples_ms'][0] = bad
            emit(self.args.candidate, candidate)
            with self.assertRaises(ValueError):
                gate.compare(self.args)

    def test_dedicated_policy_cannot_be_hosted_even_if_labels_match(self):
        for presence, wanted in (({}, 'local'), ({'CI': 'true'}, 'unknown-ci'),
                                 ({'GITHUB_ACTIONS': 'true'}, 'unknown-ci'),
                                 ({'GITHUB_ACTIONS': 'true', 'RUNNER_ENVIRONMENT': 'github-hosted'}, 'github-hosted'),
                                 ({'GITHUB_ACTIONS': 'true', 'RUNNER_ENVIRONMENT': 'self-hosted'}, 'github-self-hosted')):
            self.assertEqual(edits.runner_context(presence), wanted)
        for context in ('github-hosted', 'unknown-ci'):
            self.baseline['runner_context'] = self.candidate['runner_context'] = context
            self.approve()
            with self.assertRaisesRegex(ValueError, 'dedicated runner'):
                gate.compare(self.args)


if __name__ == '__main__':
    unittest.main()
