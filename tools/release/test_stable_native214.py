"""Fail-closed producer policy tests; synthetic source is not release evidence."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import preflight214 as p
import stable_native214 as native


class NativeEvidence(unittest.TestCase):
    def setUp(self):
        src = tempfile.TemporaryDirectory()
        self.addCleanup(src.cleanup)
        self.repo = Path(src.name)
        p.git(self.repo, "init", "-q")
        (self.repo / "example.txt").write_text("exact candidate fixture\n", encoding="utf-8")
        self.commit()

    def commit(self):
        p.git(self.repo, "add", ".")
        p.git(self.repo, "-c", "user.name=Test", "-c", "user.email=test@example.test",
              "commit", "-qm", "test fixture")
        self.sha = p.git(self.repo, "rev-parse", "HEAD").decode().strip()
        self.tree = p.git(self.repo, "rev-parse", "HEAD^{tree}").decode().strip()

    def freeze_fixture(self):
        file = self.repo / p.NORMATIVE
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"schema": 1, "version": "2.1.4", "rules": {
            "DUR-SYNTHETIC": ["check-accept", "check-reject", "native-run", "host-runtime"]
        }}), encoding="utf-8")
        self.commit()

    def test_absent_inventory_stops_before_toolchain_and_creates_no_output(self):
        out = self.repo / "must-not-exist"
        args = SimpleNamespace(repo=self.repo, commit=self.sha, tree=self.tree,
                               variant="Linux-x64", output=out)
        with patch.object(native.r, "cmd", side_effect=AssertionError("toolchain should not start")):
            with self.assertRaisesRegex(ValueError, "frozen candidate rule inventory"):
                native.build(args)
        self.assertFalse(out.exists())

    def test_dirty_tracked_checkout_and_wrong_tree_are_rejected(self):
        self.freeze_fixture()
        with self.assertRaisesRegex(ValueError, "candidate commit and tree"):
            native.source_identity(self.repo, self.sha, "0" * 40)
        initial = native.source_identity(self.repo, self.sha, self.tree)
        self.assertEqual(initial["commit"], self.sha)
        (self.repo / "example.txt").write_text("modified\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "dirty"):
            native.source_identity(self.repo, self.sha, self.tree)

    def test_wrong_native_host_cannot_continue_to_build(self):
        self.freeze_fixture()
        args = SimpleNamespace(repo=self.repo, commit=self.sha, tree=self.tree,
                               variant="Linux-x64", output=self.repo / "unpublished")
        with patch.object(native, "native_variant", return_value="macOS-arm64"), \
             patch.object(native.r, "cmd", side_effect=AssertionError("toolchain should not start")):
            with self.assertRaisesRegex(ValueError, "native host"):
                native.build(args)
        self.assertFalse(args.output.exists())


if __name__ == "__main__":
    unittest.main()
