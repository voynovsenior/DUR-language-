"""Release version and immutable source binding; no synthetic publish approval."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import preflight215 as preflight
import stability


class GateVersionTests(unittest.TestCase):
    def test_exact_same_17_gates_are_required(self):
        self.assertEqual(stability.CANDIDATES["2.1.5"][1],
                         stability.CANDIDATES["2.1.4"][1])
        self.assertEqual(len(stability.CANDIDATES["2.1.5"][1]), 17)

    def test_rejects_an_older_inventory_in_place_of_215(self):
        with self.assertRaisesRegex(ValueError, "expected stable target 2.1.5"):
            stability.read_manifest(stability.CANDIDATES["2.1.4"][0], "2.1.5")

    def test_immutable_candidate_refuses_missing_gates_and_dirty_workarounds(self):
        with tempfile.TemporaryDirectory() as name:
            repo = Path(name)
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            desired = repo / preflight.GATES
            desired.parent.mkdir()
            desired.write_bytes(stability.CANDIDATES["2.1.5"][0].read_bytes())
            subprocess.run(["git", "-C", str(repo), "add", "docs"], check=True)
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test",
                            "-c", "user.email=test@example.invalid", "commit", "-qm", "test"], check=True)
            commit = preflight.p.git(repo, "rev-parse", "HEAD").decode().strip()
            tree = preflight.p.git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
            doc = json.loads(desired.read_bytes())
            doc["gates"] = []
            desired.write_text(json.dumps(doc), encoding="utf-8")
            blocked, gates, identity, normative = preflight.candidate_inputs(repo, commit, tree)
            self.assertEqual(len(blocked), len(gates))
            self.assertEqual(len(gates), 17)
            self.assertIsNone(identity)
            self.assertIsNone(normative)
            with self.assertRaisesRegex(ValueError, "source tree mismatch"):
                preflight.candidate_inputs(repo, commit, "0" * 40)


if __name__ == "__main__":
    unittest.main()
