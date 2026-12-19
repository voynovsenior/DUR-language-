import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import bench
import release_compare214 as r


def dump(path, doc):
    raw = json.dumps(doc, sort_keys=True).encode('utf-8')
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


class ReleaseCompareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / 'dur-next'
        self.binary.write_bytes(b'actual candidate executable bytes')
        self.baseline_path = self.root / 'baseline.json'
        self.candidate_path = self.root / 'candidate.json'
        self.policy_path = self.root / 'policy.json'
        self.version = 'DUR Next 2.1.4-dev'
        self.machine = dict(system='Linux', release='kernel-ab', architecture='x86_64',
                            processor=None, logical_cpus=4, rustc='rustc version',
                            python='3.12.0', gnu_time='time (GNU Time) 1.9',
                            gnu_time_sha256='5' * 64)
        self.baseline = {
            'schema': bench.SCHEMA, 'runner_id': 'bench-01', 'samples': 20,
            'git_commit': '1' * 40, 'compiler_version': 'prior CLI',
            'compiler_commit_origin': 'operator-attested',
            'machine': self.machine, 'compiler_sha256': '3' * 64,
            'suite_sha256': '6' * 64, 'fixture_sha256': '7' * 64,
            'timings': {name: bench.measurement([2.0] * 20) for name in r.SCENARIOS},
            'sizes_bytes': {'compiler': self.binary.stat().st_size, 'built_ledger_samples': [30] * 20},
            'ledger_check_rss_samples_kib_gnu_time': [2048] * 20,
            'ledger_check_max_rss_kib_gnu_time': 2048,
        }
        self.candidate = copy.deepcopy(self.baseline)
        self.candidate.update(git_commit='2' * 40, compiler_version=self.version,
                              compiler_sha256=bench.digest(self.binary))
        self.policy = {
            'schema': r.POLICY, 'runner_id': 'bench-01', 'baseline_commit': self.baseline['git_commit'],
            'baseline_report_sha256': dump(self.baseline_path, self.baseline),
            'budgets': {name: {'max_percent': 10, 'floor': 0} for name in r.METRICS},
        }
        dump(self.candidate_path, self.candidate)
        dump(self.policy_path, self.policy)

    def verify(self, code):
        out = subprocess.run(
            [sys.executable, r.__file__, self.baseline_path, self.candidate_path,
             '--policy', self.policy_path, '--candidate-commit', '2' * 40,
             '--candidate-version', self.version, '--candidate-binary', self.binary],
            capture_output=True, check=False, text=True,
        )
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        self.assertEqual(out.stderr, '')
        report = json.loads(out.stdout)
        self.assertIs(report['valid'], code != 2)
        self.assertIs(report['within_budget'], code == 0)
        self.assertIs(report['stable_release_verified'], False)
        return report

    def test_comparison_has_exact_measured_subset(self):
        report = self.verify(0)
        self.assertEqual(set(report['metrics']), r.METRICS)
        self.assertEqual(len(report['metrics']), 11)
        self.assertEqual(report['candidate_compiler_sha256'], bench.digest(self.binary))

    def test_time_memory_and_generated_size_are_budgeted_separately(self):
        key = 'ledger.build_fresh_output'
        self.candidate['timings'][key] = bench.measurement([3.0] * 20)
        self.candidate['sizes_bytes']['built_ledger_samples'][-1] = 50
        self.candidate['ledger_check_rss_samples_kib_gnu_time'][0] = 4096
        self.candidate['ledger_check_max_rss_kib_gnu_time'] = 4096
        dump(self.candidate_path, self.candidate)
        report = self.verify(1)
        regressed = {name for name, row in report['metrics'].items() if not row['within_budget']}
        self.assertEqual(regressed, {'timing.' + key + '.p95_ms', r.NATIVE_BYTES, r.PEAK_RSS})

    def test_compiler_size_requires_the_actual_measured_bytes(self):
        self.binary.write_bytes(b'wrong artifact')
        self.assertIn('executable bytes', self.verify(2)['error'])

    def test_checkout_fallback_or_missing_attestation_is_invalid_on_either_side(self):
        for side in ('baseline', 'candidate'):
            for origin in ('benchmark-checkout-head', None):
                with self.subTest(side=side, origin=origin):
                    baseline, candidate = copy.deepcopy(self.baseline), copy.deepcopy(self.candidate)
                    side_doc = baseline if side == 'baseline' else candidate
                    if origin is None:
                        side_doc.pop('compiler_commit_origin')
                    else:
                        side_doc['compiler_commit_origin'] = origin
                    policy = dict(self.policy, baseline_report_sha256=dump(self.baseline_path, baseline))
                    dump(self.policy_path, policy)
                    dump(self.candidate_path, candidate)
                    self.assertIn('explicitly attested', self.verify(2)['error'])

    def test_approval_pins_exact_baseline_bytes(self):
        with self.baseline_path.open('ab') as stream:
            stream.write(b'\n')
        self.assertIn('approved input', self.verify(2)['error'])

    def test_rejects_missing_or_incomparable_protocol_evidence(self):
        for bad in (
            lambda doc: doc.update(runner_id=None),
            lambda doc: doc['timings'].pop('ledger.build_fresh_output'),
            lambda doc: doc.update(ledger_check_rss_samples_kib_gnu_time=[]),
            lambda doc: doc['machine'].update(gnu_time_sha256='8' * 64),
            lambda doc: doc['timings']['ledger.build_fresh_output'].update(p95_ms=1.0),
            lambda doc: doc['timings']['ledger.build_fresh_output']['samples_ms'].__setitem__(0, True),
            lambda doc: doc.update(git_commit='9' * 40),
        ):
            with self.subTest(bad=bad):
                candidate = copy.deepcopy(self.candidate)
                bad(candidate)
                dump(self.candidate_path, candidate)
                self.verify(2)

    def test_rejects_duplicate_fields_and_absent_budget(self):
        raw = self.candidate_path.read_bytes()
        self.candidate_path.write_bytes(b'{"samples":20,' + raw[1:])
        self.assertIn('duplicate', self.verify(2)['error'])
        dump(self.candidate_path, self.candidate)
        self.policy['budgets'].pop(r.PEAK_RSS)
        dump(self.policy_path, self.policy)
        self.assertIn('policy budgets', self.verify(2)['error'])


if __name__ == '__main__':
    unittest.main()
