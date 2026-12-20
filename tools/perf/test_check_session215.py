import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, call, patch

from check_session215 import Client, LARGE_STATEMENTS_PER_FILE, check_discarded_overlay, check_saved_oracles, check_version, make_large_corpus, project_frame, report_key, revision_sha256, run
from edit_workload215 import ENTRY, PROVIDER, changed


class CheckSessionCorpus(unittest.TestCase):
    def test_large_fixture_uses_real_assignment_lines_within_source_limits(self):
        base, _, _ = make_large_corpus()
        self.assertEqual(len(base), 51)
        self.assertLess(sum(map(len, base.values())), 1_048_576)
        self.assertTrue(all(len(data) < 65_536 for data in base.values()))
        counts = {name: len(re.findall(rb"^a\+=\d;\n", source, re.MULTILINE))
                  for name, source in base.items() if name != ENTRY}
        self.assertEqual(set(counts.values()), {LARGE_STATEMENTS_PER_FILE})
        self.assertEqual(sum(counts.values()), 100_000)

    def test_overlay_frame_contains_only_changed_files_and_byte_lengths(self):
        base = {"main.dur": b"saved", "lib/a.dur": b"saved2"}
        new = {**base, "lib/a.dur": "🦀\n".encode()}
        self.assertEqual(project_frame(base, new), b"DUR-OVERLAY-1\nlib/a.dur\t5\n" + "🦀\n".encode())
        self.assertEqual(project_frame(base, base), b"DUR-OVERLAY-1\n")

    def test_exact_version_is_selected_and_development_never_impersonates_stable(self):
        for version in ("2.1.5", "2.1.5-dev"):
            label = "DUR Next " + version
            for newline in (b"\n", b"\r\n"):
                result = subprocess.CompletedProcess([], 0, label.encode() + newline, b"")
                self.assertEqual(check_version(result, version), label)
                other = "2.1.5" if version.endswith("-dev") else "2.1.5-dev"
                with self.assertRaises(ValueError):
                    check_version(result, other)
            for out, err, rc in ((label + " \n", "", 0), (label + "\n", "err", 0),
                                 (label + "\n", "", 1), ("DUR Next 2.1.6\n", "", 0)):
                with self.assertRaises(ValueError):
                    check_version(subprocess.CompletedProcess([], rc, out.encode(), err.encode()), version)
        for missing in (None, "0" * 40):
            with self.assertRaisesRegex(ValueError, "requires an exact"):
                run(None, 4, 3, None, expected_version="2.1.5", commit=missing)

    def test_revision_identity_commits_file_names_bytes_and_all_four_edits(self):
        base, body, signature = make_large_corpus()
        stale = {**body, PROVIDER: signature[PROVIDER]}
        hashes = [revision_sha256(x) for x in (base, body, stale, signature)]
        self.assertEqual(len(set(hashes)), 4)
        self.assertEqual(revision_sha256(dict(reversed(list(base.items())))), hashes[0])
        renamed = dict(base)
        renamed["renamed.dur"] = renamed.pop(PROVIDER)
        self.assertNotEqual(revision_sha256(renamed), hashes[0])

    def test_saved_oracles_materialize_each_revision_and_reject_any_divergent_sample(self):
        revisions = {"base": {ENTRY: b"old"}, "stale_signature": {ENTRY: b"old", PROVIDER: b"new"}}
        accepted = {"ok": True, "diagnostic": None}
        stale = {"ok": False, "diagnostic": {"primary": {"start": 1}}}
        expected = {"base": accepted, "stale_signature": stale}
        inputs = []

        def observe(compiler, cwd, env):
            snapshot = {p.name: p.read_bytes() for p in cwd.iterdir()}
            self.assertEqual(snapshot, revisions[cwd.name])
            inputs.append(cwd.name)
            return 5000.0, expected[cwd.name]

        observed = {label: {report_key(report)} for label, report in expected.items()}
        with tempfile.TemporaryDirectory() as work, patch("check_session215.fresh", side_effect=observe):
            root = Path(work)
            (root / ENTRY).write_bytes(b"untouched")
            check_saved_oracles(None, root, {}, revisions, observed)
            self.assertEqual(inputs, ["base", "stale_signature"])
            for wrong_offset in (2, True):
                # On a single iteration both overlay paths can agree on the
                # same bad offset while all other samples match the oracle.
                bad = report_key({"ok": False, "diagnostic": {"primary": {"start": wrong_offset}}})
                mismatch = {**observed, "stale_signature": observed["stale_signature"] | {bad}}
                with self.assertRaisesRegex(ValueError, "stale_signature: overlay diagnostics"):
                    check_saved_oracles(None, root, {}, revisions, mismatch)
            self.assertEqual(list(root.iterdir()), [root / ENTRY])
            self.assertEqual((root / ENTRY).read_bytes(), b"untouched")

    def test_discard_checks_full_diagnostics_and_uses_plain_saved_file_request(self):
        base, stale = {ENTRY: b"saved"}, {ENTRY: b"unsaved"}
        ok, bad = {"ok": True}, {"ok": False, "diagnostic": {"start": 2}}
        observed = {"stale_signature": {report_key(bad)}, "unchanged": {report_key(ok)}}
        for replies, fails in (((bad, ok), False), ((bad, bad), True),
                               (({"ok": False, "diagnostic": {"start": 3}}, ok), True)):
            client = Mock()
            client.check.side_effect = [(0, x, {}) for x in replies]
            if fails:
                with self.assertRaisesRegex(ValueError, "discarding overlay"):
                    check_discarded_overlay(client, base, stale, observed)
            else:
                check_discarded_overlay(client, base, stale, observed)
                self.assertEqual(client.check.call_args_list,
                                 [call(project_frame(base, stale)), call(None)])

    def test_large_edits_modify_only_the_intended_sources(self):
        base, body, signature = make_large_corpus()
        stale = {**body, PROVIDER: signature[PROVIDER]}
        self.assertEqual(changed(base, body), [PROVIDER])
        self.assertEqual(changed(body, stale), [PROVIDER])
        self.assertEqual(changed(stale, signature), [ENTRY])
        self.assertIn(b"bias(int n,int delta)", stale[PROVIDER])
        self.assertIn(b"settings.bias(total)", stale[ENTRY])
        self.assertIn(b"settings.bias(total,3)", signature[ENTRY])


class CheckSessionTransport(unittest.TestCase):
    def test_deadline_includes_writing_an_unread_project_frame(self):
        real_popen = subprocess.Popen

        def sleeping_compiler(_command, **kwargs):
            return real_popen([sys.executable, "-c", "import time; time.sleep(20)"], **kwargs)

        with (tempfile.TemporaryDirectory() as work,
              patch("check_session215.subprocess.Popen", side_effect=sleeping_compiler)):
            client = Client(sys.executable, Path(work), os.environ, timeout=0.25)
            start = time.monotonic()
            try:
                with self.assertRaisesRegex(TimeoutError, "did not answer"):
                    client.check(b"x" * (512 * 1024))
            finally:
                client.close()
            self.assertLess(time.monotonic() - start, 8)
            self.assertIsNotNone(client.process.poll())


if __name__ == "__main__":
    unittest.main()
