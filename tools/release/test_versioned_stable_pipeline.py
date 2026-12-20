"""Cross-version stable fixtures, not a release build."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_matrix214 as matrix
import preflight214 as p
import repro214 as r
import stable_pipeline215 as policy


class StablePipelineVersions(unittest.TestCase):
    def test_explicit_version_selects_frozen_inputs_and_workflow(self):
        target = policy.target("2.1.5")
        self.assertEqual(target.compiler_version, "DUR Next 2.1.5")
        self.assertEqual(target.normative, "docs/specification/DUR-2.1.5-stable-rules.json")
        self.assertEqual(target.workflow("repro"), ".github/workflows/2.1.5-stable-repro.yml")
        with patch.object(p, "verify_asset", return_value={"fixture": True}) as verify:
            self.assertEqual(policy.verify_asset(b"fixture", "Linux-x64"), {"fixture": True})
            verify.assert_called_once_with(b"fixture", "Linux-x64", version="2.1.5")
        with self.assertRaisesRegex(ValueError, "unsupported stable candidate"):
            policy.target("2.1.5-dev")

    def test_214_inventory_cannot_satisfy_215(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            old = repo / policy.target("2.1.4").normative
            old.parent.mkdir(parents=True)
            old.write_text('{"schema":1,"version":"2.1.4","rules":{"DUR-FIXTURE":'
                           '["check-accept","check-reject","native-run","host-runtime"]}}')
            p.git(repo, "init", "-q")
            p.git(repo, "add", ".")
            p.git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-qm", "fixture")
            commit = p.git(repo, "rev-parse", "HEAD").decode().strip()
            tree = p.git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
            self.assertEqual(matrix.frozen_identity(repo, commit, tree)["version"], "2.1.4")
            with self.assertRaisesRegex(ValueError, "DUR-2.1.5-stable-rules.json"):
                matrix.frozen_identity(repo, commit, tree, version="2.1.5")

    def test_215_native_identification_agrees_with_stable_specification(self):
        # Shared synthetic language fixtures exercise all six operations. The
        # producer precheck validates inputs only; this does not execute them.
        import stable_spec215 as spec
        from test_stable_spec215 import CASES, NORMATIVE

        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            rules, cases = repo / spec.NORMATIVE, repo / spec.FIXTURES
            rules.parent.mkdir(parents=True)
            rules.write_text(json.dumps(NORMATIVE), encoding="utf-8")
            cases.write_text(json.dumps(CASES), encoding="utf-8")
            p.git(repo, "init", "-q")

            def commit():
                p.git(repo, "add", "-A")
                p.git(repo, "-c", "user.name=Test", "-c", "user.email=fixture@example.invalid",
                      "commit", "-qm", "synthetic release-input fixture")
                return tuple(p.git(repo, "rev-parse", expr).decode().strip()
                             for expr in ("HEAD", "HEAD^{tree}"))

            exact = commit()
            spec_identity, _, _ = spec.tracked(repo, *exact)
            self.assertEqual(matrix.frozen_identity(repo, *exact, version="2.1.5"), spec_identity)
            # If a declaration loses its executable counterpart, neither native
            # nor repro observation should consume expensive release runners.
            broken = deepcopy(CASES)
            broken["cases"] = [c for c in broken["cases"] if c["operation"] != "profile-reject"]
            cases.write_text(json.dumps(broken), encoding="utf-8")
            exact = commit()
            with self.assertRaisesRegex(ValueError, "lack tracked fixtures"):
                matrix.frozen_identity(repo, *exact, version="2.1.5")

            # The 2.1.4 four-operation inventory remains insufficient for 2.1.5.
            incomplete = deepcopy(NORMATIVE)
            del incomplete["rules"]["DUR-TEST-PROFILE"]
            rules.write_text(json.dumps(incomplete), encoding="utf-8")
            exact = commit()
            with self.assertRaisesRegex(ValueError, "explicit acceptance and rejection"):
                matrix.frozen_identity(repo, *exact, version="2.1.5")

    def test_215_stable_repro_uses_both_its_own_profile_and_archive(self):
        variant = "Linux-x64"
        building = {"rustc": f"release: {r.PIN}\nhost: {r.VARIANTS[variant]}"}
        data = {"size": 1, "sha256": "1"*64}
        prefix = "DUR-Next-2.1.5-Linux-x64"
        doc = {"schema": 1, "profile": "dur215-repro-v1", "variant": variant, "lane": "a",
               "commit": "a"*40, "tree": "b"*40, "build": building, "cli": data,
               "archive": {"name": prefix+".zip", **data, "members": {prefix+"/dur-next": data}}}
        r.validate_record(doc, variant, "a", doc["commit"], archive_version="2.1.5")
        for version in ("2.1.4", "2.1.4-dev"):
            with self.assertRaisesRegex(ValueError, "schema/profile"):
                r.validate_record(doc, variant, "a", doc["commit"], archive_version=version)
        doc["archive"]["name"] = "DUR-Next-2.1.5-dev-Linux-x64.zip"
        with self.assertRaisesRegex(ValueError, "archive name or version"):
            r.validate_record(doc, variant, "a", doc["commit"], archive_version="2.1.5")


if __name__ == "__main__":
    unittest.main()
