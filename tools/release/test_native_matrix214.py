"""Synthetic matrix fixtures test rejection behavior only; never release evidence."""
import json
from pathlib import Path
import tempfile
import unittest

import native_matrix214 as matrix
import preflight214 as p
import stable_native214 as native
import test_preflight214 as fixtures


class NativeMatrix(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.identity = {"repository": p.REPO, "version": p.VERSION, "commit": "1" * 40,
                         "tree": "2" * 40, "normative_sha256": "3" * 64}
        for variant in p.HOSTS:
            prefix = f"DUR-Next-{p.VERSION}-{variant}"
            suffix = ".exe" if variant.startswith("Windows") else ""
            archive = fixtures.Preflight.zip({f"{prefix}/{name}": b"synthetic only" for name in
                                             ("dur"+suffix, "dur-next"+suffix, "LICENSE.txt", "README-RU.md")})
            root = self.root / f"stable-native-{variant}-attempt-2"
            root.mkdir()
            (root / f"{prefix}.zip").write_bytes(archive)
            host = p.repro214.VARIANTS[variant]
            doc = {"schema": 1, "kind": "stable-native-host-observation", "candidate": self.identity,
                   "variant": variant, "host": host, "compiler_version": p.CLI_VERSION,
                   "rustc": f"release: {p.repro214.PIN}\nhost: {host}", "asset": p.verify_asset(archive, variant),
                   "checks": dict.fromkeys(native.CHECKS, True), "fresh_source_export": True,
                   "fresh_build_directory": True, "actions_provenance_attested": False, "publish_allowed": False}
            (root / "host-observation.json").write_text(json.dumps(doc))
        self.linux = self.root / "stable-native-Linux-x64-attempt-2"

    def collect(self):
        return matrix.collect(self.root, self.identity, 2)

    def test_exact_matrix_is_not_a_release_receipt(self):
        doc = self.collect()
        self.assertEqual(set(doc["hosts"]), p.HOSTS)
        self.assertNotEqual(doc["kind"], "native")
        self.assertFalse(doc["actions_provenance_attested"])
        self.assertFalse(doc["publish_allowed"])

    def test_stale_attempt_and_missing_host(self):
        with self.assertRaisesRegex(ValueError, "host artifact"):
            matrix.collect(self.root, self.identity, 1)
        self.linux.rename(self.linux.with_name("some-other-job"))
        with self.assertRaisesRegex(ValueError, "host artifact"):
            self.collect()

    def test_substituted_zip_rejected(self):
        path = next(self.linux.glob("*.zip"))
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "actual ZIP bytes"):
            self.collect()

    def test_wrong_version_candidate_check_or_attestation(self):
        path = self.linux / "host-observation.json"
        doc = json.loads(path.read_bytes())
        for field, value in (("compiler_version", p.CLI_VERSION + "-dev"), ("schema", True),
                             ("actions_provenance_attested", True), ("fresh_build_directory", False),
                             ("candidate", dict(self.identity, tree="0"*40)), ("checks", {}),
                             ("rustc", f"release: wrong\nhost: {doc['host']}")):
            with self.subTest(field=field):
                path.write_text(json.dumps(dict(doc, **{field:value})))
                with self.assertRaises(ValueError):
                    self.collect()

    def test_missing_normative_family_is_rejected_before_native_jobs(self):
        file = self.root / p.NORMATIVE
        file.parent.mkdir(parents=True)
        file.write_text(json.dumps({"schema":1,"version":p.VERSION,"rules":{"DUR-T":["check-accept"]}}))
        p.git(self.root, "init", "-q")
        p.git(self.root, "add", p.NORMATIVE)
        p.git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.test",
              "commit", "-qm", "synthetic fixture")
        sha = p.git(self.root, "rev-parse", "HEAD").decode().strip()
        tree = p.git(self.root, "rev-parse", "HEAD^{tree}").decode().strip()
        with self.assertRaisesRegex(ValueError, "missing normative"):
            matrix.frozen_identity(self.root, sha, tree)


if __name__ == "__main__":
    unittest.main()
