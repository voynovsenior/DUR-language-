"""Contract tests through the public CLI; verified examples below are synthetic."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import stability


class GateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / "inventory.json"
        self.report = self.root / "report.txt"
        self.report.write_bytes(b"synthetic test evidence, not a release attestation")
        self.record = {
            "path": self.report.name, "sha256": hashlib.sha256(self.report.read_bytes()).hexdigest()
        }
        self.obj = {
            "schema_version": 1, "target": "1.4.1", "gates": [
                {"id": k, "status": "blocked", "reason": "Synthetic test blocker.", "evidence": []}
                for k in stability.REQUIRED
            ]
        }

    def run_cli(self, *args, default=False):
        command = [sys.executable, "-B", str(Path(stability.__file__).resolve())]
        if not default:
            command += ["--manifest", str(self.file)]
        return subprocess.run(command + list(args), cwd=self.root, capture_output=True,
                              text=True, timeout=15)

    def save(self, data=None):
        self.file.write_text(json.dumps(self.obj if data is None else data), encoding="utf-8")

    def expect(self, code, *, default=False, flags=("--require-stable", "--json")):
        result = self.run_cli(*flags, default=default)
        self.assertEqual(result.returncode, code, (result.stderr, result.stdout))
        data = json.loads(result.stdout)
        self.assertEqual(data["valid"], code != 2)
        self.assertEqual(data["stable"], code == 0 and not data.get("blocked"))
        return data

    def verify_all(self):
        for gate in self.obj["gates"]:
            gate.update(status="verified", evidence=[dict(self.record)], reason="Synthetic pass.")
        self.save()

    def test_checked_in_inventory_is_valid_from_arbitrary_cwd(self):
        # This is intentionally status-neutral: a genuinely verified future inventory may pass.
        result = self.run_cli("--json", default=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads(result.stdout)
        self.assertTrue(state["valid"])
        self.assertEqual(state["stable"], not state["blocked"])
        self.assertEqual(state["required"], len(stability.REQUIRED))
        self.assertTrue(all(g["criterion"].strip() for g in state["gates"]))

    def test_214_selects_a_distinct_policy(self):
        result = self.run_cli("--candidate", "2.1.4", "--require-stable", "--json", default=True)
        self.assertIn(result.returncode, (0, 1), result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["target"], "2.1.4")
        self.assertEqual(report["required"], len(stability.REQUIRED) + 2)
        self.assertIn("compiler.performance-regression", [g["id"] for g in report["gates"]])
        self.save()
        self.expect(2, flags=("--candidate", "2.1.4", "--json"))
        self.obj["target"] = "2.1.4"
        self.save()
        self.expect(2, flags=("--candidate", "2.1.4", "--json"))

    def test_intentionally_blocked_inventory(self):
        self.save()
        report = self.expect(1)
        self.assertEqual(report["verified"], 0)
        self.assertEqual(set(report["blocked"]), set(stability.REQUIRED))
        self.assertEqual(self.run_cli("--json").returncode, 0)
        self.assertIn("BLOCKED", self.run_cli().stdout)
        self.assertEqual(self.run_cli("--require-stable").returncode, 1)

    def test_fully_verified_requires_all_gates_and_evidence(self):
        self.verify_all()
        self.obj["gates"].reverse()
        self.save()
        report = self.expect(0)
        self.assertEqual(report["verified"], len(stability.REQUIRED))
        self.assertEqual(report["blocked"], [])
        self.assertEqual([g["id"] for g in report["gates"]], list(stability.REQUIRED))
        self.obj["gates"][0]["status"] = "blocked"
        self.save()
        self.assertEqual(self.expect(1)["verified"], len(stability.REQUIRED) - 1)

    def test_cannot_weaken_policy_by_modifying_manifest(self):
        changes = [
            lambda obj: obj.pop("gates"),
            lambda obj: obj.update(schema_version=True),
            lambda obj: obj.update(schema_version=2),
            lambda obj: obj.update(schema_version=1.0),
            lambda obj: obj.update(target="1.4.1-alpha.1"),
            lambda obj: obj.update(ignore_blockers=True),
            lambda obj: obj.update(gates={}),
            lambda obj: obj["gates"].pop(),
            lambda obj: obj["gates"].append(obj["gates"][0]),
            lambda obj: obj["gates"][0].update(id="unknown"),
            lambda obj: obj["gates"][0].update(id=obj["gates"][1]["id"]),
            lambda obj: obj["gates"][0].update(id=[]),
            lambda obj: obj["gates"][0].update(status="waived"),
            lambda obj: obj["gates"][0].update(status="verified"),
            lambda obj: obj["gates"][0].update(evidence="CI passed"),
            lambda obj: obj["gates"][0].update(criterion="free pass"),
            lambda obj: obj["gates"][0].update(reason="  "),
        ]
        for change in changes:
            obj = deepcopy(self.obj)
            change(obj)
            with self.subTest(obj=obj):
                self.save(obj)
                self.expect(2)

    def test_malformed_and_unreadable_json(self):
        self.expect(2)  # missing file
        for data in (b"{", b'{"a": 1, "a": 2}', b'{"nested":{"a":1,"a":2}}',
                     b'{"a":NaN}', b"null", b"[]", b"\xff", b" " * (stability.MAX_MANIFEST+1)):
            with self.subTest(data=data[:30]):
                self.file.write_bytes(data)
                self.expect(2)
        result = self.run_cli("--require-stable")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid stability inventory", result.stderr)

    def test_bad_evidence_fails_closed_even_when_gate_is_blocked(self):
        cloned = lambda **changes: dict(self.record, **changes)
        for records in (
            ["pass"], [cloned(path="")], [cloned(path="absent.txt")],
            [cloned(path="../report.txt")], [cloned(path="./report.txt")],
            [cloned(path="/etc/hosts")], [cloned(path="C:\\report.txt")],
            [cloned(sha256=3)], [cloned(sha256="0"*64)], [cloned(sha256="INVALID")],
            [cloned(extra=True)], [self.record, self.record],
        ):
            with self.subTest(records=records):
                self.obj["gates"][0]["evidence"] = records
                self.save()
                self.expect(2, flags=("--json",))

    def test_changed_or_empty_evidence_cannot_authorize_release(self):
        self.verify_all()
        self.report.write_bytes(b"changed")
        self.expect(2)
        self.report.write_bytes(b"")
        for gate in self.obj["gates"]:
            gate["evidence"][0]["sha256"] = hashlib.sha256(b"").hexdigest()
        self.save()
        self.expect(2)

    def test_symlink_to_external_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as external:
            outside = Path(external) / "external.txt"
            outside.write_bytes(self.report.read_bytes())
            alias = self.root / "link.txt"
            try:
                alias.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.obj["gates"][0]["evidence"] = [dict(self.record, path="link.txt")]
            self.save()
            self.expect(2)


if __name__ == "__main__":
    unittest.main()
