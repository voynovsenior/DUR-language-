import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bench
import compare


class BenchmarkTests(unittest.TestCase):
    def test_p95_nearest_rank_and_median(self):
        result = bench.measurement(list(range(20, 0, -1)))
        self.assertEqual((result['median_ms'], result['p95_ms']), (10.5, 19))
        for bad in ([], [float('nan')], [-1], [float('inf')]):
            with self.assertRaises(ValueError):
                bench.measurement(bad)

    def test_exit_and_stdout_are_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            for code in ('print(99)', 'raise SystemExit(2)'):
                with self.assertRaises(RuntimeError):
                    bench.execute([sys.executable, '-c', code], cwd, {}, '42')
            self.assertEqual(bench.execute([sys.executable, '-c', 'print(42)'], cwd, {}, '42')[0], '42')

    def test_real_edits_to_minimal_two_module_project(self):
        with tempfile.TemporaryDirectory() as folder:
            wd = Path(folder)
            initial = bench.edit_inputs(wd, 0).read_bytes()
            self.assertEqual(bench.edit_inputs(wd, 1).read_bytes(), initial)
            self.assertIn('n + 2', (wd / 'values.dur').read_text())
            self.assertNotEqual(bench.edit_inputs(wd, 2).read_bytes(), initial)
            self.assertIn('int d', (wd / 'values.dur').read_text())

    def test_capabilities_removed(self):
        with mock.patch.dict(os.environ, {'DUR_NET_ADDR': '127.0.0.1:99', 'DUR_STORAGE_ROOT': '.'}):
            env = bench.safe_env()
            self.assertNotIn('DUR_NET_ADDR', env)
            self.assertNotIn('DUR_STORAGE_ROOT', env)
            self.assertEqual(env['CARGO_NET_OFFLINE'], 'true')

    def test_regression_gate_and_refusal_of_incomparable_reports(self):
        base = dict(schema=bench.SCHEMA, samples=20, machine={'architecture': 'a'}, fixture_sha256='fixture',
                    suite_sha256='suite', runner_id='bench-a', timings={'check': bench.measurement([2.0] * 20)})
        now = copy.deepcopy(base)
        self.assertEqual(compare.compare(base, now, 10, 0.1), [])
        now['timings']['check']['samples_ms'] = [3.0] * 20
        self.assertEqual(len(compare.compare(base, now, 10, 0.1)), 1)
        for key, value in [('runner_id', None), ('samples', 3), ('fixture_sha256', 'x'), ('timings', {})]:
            with self.assertRaises(ValueError):
                compare.compare(base, dict(base, **{key: value}), 10, 0.1)


if __name__ == '__main__':
    unittest.main()
