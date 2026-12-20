import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile

import check_dev_download215 as checker

SCRIPT = Path(checker.__file__).resolve()


class Download(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.outer = Path(tmp.name) / "download.zip"
        self.name = "DUR-Next-2.1.5-dev-Linux-x64.zip"
        self.inner = b"fixture inner package bytes"
        self.digest = hashlib.sha256(self.inner).hexdigest()
        self.receipt = {"archive": self.name, "commit": "a" * 40, "publish_allowed": False,
                        "ref": "refs/heads/dev/dur-2.1.5-readiness", "repository": "voynovsenior/DUR-language-",
                        "run_attempt": 1, "run_id": 162, "schema": "dur-2.1.5-dev-package/1",
                        "sha256": self.digest, "stable": False, "variant": "Linux-x64", "version": "2.1.5-dev"}

    def write(self, extra=None, checksum=None):
        with warnings.catch_warnings(), zipfile.ZipFile(self.outer, "w") as archive:
            warnings.simplefilter("ignore", UserWarning)
            archive.writestr(self.name, self.inner)
            archive.writestr(self.name + ".json", json.dumps(self.receipt, sort_keys=True) + "\n")
            archive.writestr(self.name + ".sha256", checksum or f"{self.digest}  {self.name}\n")
            if extra:
                archive.writestr(extra, self.inner)
        return hashlib.sha256(self.outer.read_bytes()).hexdigest()

    def cli(self, outer):
        return subprocess.run([sys.executable, str(SCRIPT), str(self.outer), "--variant", "Linux-x64",
                               "--commit", "a" * 40, "--attempt", "1", "--run", "162",
                               "--outer-sha256", outer], capture_output=True, text=True)

    def test_exact(self):
        result = self.cli(self.write())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.digest, result.stdout)

    def test_wrong_github_digest(self):
        self.write()
        self.assertIn("supplied GitHub digest", self.cli("0" * 64).stderr)

    def test_duplicate_unexpected_name_and_inner_checksum(self):
        for extra in (self.name, "../another.zip"):
            with self.subTest(extra=extra):
                self.assertIn("member", self.cli(self.write(extra=extra)).stderr)
        self.assertIn("inner package digest", self.cli(self.write(checksum="wrong")).stderr)

    def test_wrong_attempt_commit_or_stability(self):
        for k, v in (("commit", "b" * 40), ("stable", True), ("run_attempt", 2), ("publish_allowed", 0)):
            with self.subTest(key=k):
                original = self.receipt[k]
                self.receipt[k] = v
                result = self.cli(self.write())
                self.assertEqual(result.returncode, 2)
                self.assertIn("receipt", result.stderr)
                self.receipt[k] = original
