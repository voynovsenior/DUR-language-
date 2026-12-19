import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import edit_workload215 as edits


class EditWorkloadTests(unittest.TestCase):
    def test_scoped_corpus_is_reproducible_and_edits_have_exact_file_sets(self):
        revisions, answers = edits.make_corpus(24)
        self.assertEqual((revisions, answers), edits.make_corpus(24))
        self.assertEqual(len(revisions[0]), 27)
        self.assertEqual(edits.changed(revisions[0], revisions[1]), ['settings.dur'])
        self.assertEqual(edits.changed(revisions[1], revisions[2]), ['main.dur', 'settings.dur'])
        self.assertEqual(edits.changed(revisions[0], revisions[0]), [])
        self.assertEqual(tuple(n - answers[0] for n in answers), (0, 1, 2))
        self.assertNotEqual(edits.contents(revisions[0]), edits.contents(revisions[1]))
        self.assertNotEqual(edits.contents(edits.make_corpus(4)[0][0]),
                            edits.contents(edits.make_corpus(5)[0][0]))
        self.assertIn(b'import common;', revisions[0]['worker_00.dur'])
        self.assertIn(b'import common;', revisions[0]['worker_23.dur'])
        self.assertIn(b'settings.bias(total, 3)', revisions[2]['main.dur'])
        for width in (0, 3, 33, True):
            with self.assertRaises(ValueError):
                edits.make_corpus(width)

    def test_applying_edits_checks_predecessor_and_keeps_unedited_files(self):
        revisions, _ = edits.make_corpus(4)
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            edits.write_revision(path, revisions[0], {})
            time_before = (path / 'main.dur').stat().st_mtime_ns
            edits.write_revision(path, revisions[1], revisions[0])
            self.assertEqual((path / 'main.dur').stat().st_mtime_ns, time_before)
            edits.verify_revision(path, revisions[1])
            (path / 'settings.dur').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'predecessor changed'):
                edits.write_revision(path, revisions[2], revisions[1])
            with self.assertRaisesRegex(ValueError, 'compiled fixture changed'):
                edits.verify_revision(path, revisions[1])

    def test_isolated_path_and_tools_are_replaced(self):
        empty = Path('empty')
        env = edits.no_toolchain(empty, {'Path': '/old', 'RUSTUP_HOME': 'old', 'RUSTC': 'old',
                                        'RUSTC_WRAPPER': 'old', 'CARGO_NET_OFFLINE': 'true'})
        self.assertNotIn('Path', env)
        self.assertNotIn('RUSTC_WRAPPER', env)
        self.assertEqual(env['PATH'], str(empty))
        self.assertEqual(env['CARGO_NET_OFFLINE'], 'true')
        self.assertEqual(env['RUSTC'], os.fspath(empty / 'rustc'))

    def test_timing_validates_real_process_result_contract(self):
        def simulate(code, stdout, stderr=b'', *, stale=False):
            outcome = mock.Mock(returncode=code, stdout=stdout, stderr=stderr)
            with mock.patch.object(edits.subprocess, 'run', return_value=outcome):
                return edits.check_elapsed(Path('dur-next'), Path('sample'), {}, stale=stale)

        self.assertGreaterEqual(simulate(0, b'{"ok":true,"diagnostic":null}'), 0)
        valid_stale = (b'{"ok":false,"diagnostic":{"stage":"type",'
                       b'"message":"wrong number of arguments for bias: expected 2, found 1"}}')
        self.assertGreaterEqual(simulate(1, valid_stale, stale=True), 0)
        for args in [(1, b'{"ok":true,"diagnostic":null}'),
                     (0, b'{"ok":1,"diagnostic":null}'),
                     (0, b'{"ok":true,"diagnostic":null}', b'warning'),
                     (0, b'{"ok":true,"ok":true,"diagnostic":null}')]:
            with self.assertRaises((ValueError, RuntimeError)):
                simulate(*args)
        for args in [(2, valid_stale),
                     (1, valid_stale.replace(b'"type"', b'"load"')),
                     (1, valid_stale.replace(b'found 1', b'found 3'))]:
            with self.assertRaises(RuntimeError):
                simulate(*args, stale=True)


if __name__ == '__main__':
    unittest.main()
