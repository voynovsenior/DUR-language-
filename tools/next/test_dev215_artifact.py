import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import dev215_artifact as dev


class TestedDevelopmentArtifact(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.dist = self.root / "dist-next"
        self.dist.mkdir()
        self.sha = "a" * 40
        git = patch.object(dev.subprocess, "check_output", return_value=self.sha + "\n")
        git.start()
        self.addCleanup(git.stop)

    def inputs(self, variant):
        path = self.dist / f"DUR-Next-2.1.5-dev-{variant}.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("README.txt", "test fixture")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        sums = path.with_suffix(".zip.sha256")
        sums.write_bytes(f"{digest}  {path.name}\n".encode("ascii"))
        return path, sums, digest

    def test_exact_package_and_run_identity_for_all_hosts(self):
        for variant in dev.VARIANTS:
            with self.subTest(variant=variant):
                path, _, digest = self.inputs(variant)
                receipt = dev.describe(self.root, variant, self.sha, 44, 2)
                self.assertEqual(json.loads(receipt.read_bytes()), {
                    "schema": "dur-2.1.5-dev-package/1",
                    "repository": dev.REPO, "ref": dev.REF,
                    "commit": self.sha, "run_id": 44, "run_attempt": 2,
                    "variant": variant, "version": "2.1.5-dev",
                    "archive": path.name, "sha256": digest,
                    "stable": False, "publish_allowed": False,
                })
                with self.assertRaises(FileExistsError):
                    dev.describe(self.root, variant, self.sha, 44, 2)

    def test_wrong_commit_incomplete_artifact_or_tampered_archive_cannot_upload(self):
        variant = "Linux-x64"
        path, sums, _ = self.inputs(variant)
        with self.assertRaisesRegex(ValueError, "checkout"):
            dev.describe(self.root, variant, "b" * 40, 44, 2)
        sums.unlink()
        with self.assertRaisesRegex(ValueError, "missing regular file"):
            dev.describe(self.root, variant, self.sha, 44, 2)
        path, _, _ = self.inputs(variant)
        path.write_bytes(b"wrong package")
        with self.assertRaisesRegex(ValueError, "sidecar does not match"):
            dev.describe(self.root, variant, self.sha, 44, 2)
        self.assertFalse(path.with_suffix(".zip.json").exists())

    def test_invalid_run_and_variant_are_rejected(self):
        for variant, run, attempt in (("../Linux-x64", 1, 1), ("Linux-x64", 0, 1), ("Linux-x64", 1, 0)):
            with self.subTest(variant=variant, run=run), self.assertRaises(ValueError):
                dev.describe(self.root, variant, self.sha, run, attempt)
