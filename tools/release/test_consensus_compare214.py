"""Synthetic reports use different CPUs only to test comparator policy."""
import json
from pathlib import Path
import tempfile
import unittest

import consensus_compare214 as c


class MatrixEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.commit = "a" * 40
        self.rust = "1.100.1"
        self.ids = {"return", "rollback"}
        self.report = {"schema": 1, "profile": c.PROFILE, "commit": self.commit, "passed": True,
                       "cases": [{"id": name, "passed": True, "observed": value}
                                 for name, value in [("return", 42), ("rollback", {"code": 8, "before": "0700"})]]}

    def lane(self, name, cpu, report=None):
        path = self.root / name
        path.write_text(json.dumps({"schema": 1, "linux_cpu": cpu, "rust_host": c.PAIR[cpu],
                                    "rust_release": self.rust, "profile_report": report or self.report}),
                        encoding="utf-8")
        return path

    def compare(self, x, a):
        return c.compare(x, a, self.commit, self.rust, self.ids)

    def test_equal_observations_on_distinct_native_cpus(self):
        result = self.compare(self.lane("x", "x86_64"), self.lane("a", "aarch64"))
        self.assertTrue(result["passed"])
        self.assertFalse(result["stable_release_verified"])
        self.assertEqual(result["cases"], 2)

    def test_unequal_trap_or_state_rejected(self):
        x = self.lane("x", "x86_64")
        self.report["cases"][1]["observed"]["code"] = 9
        with self.assertRaisesRegex(ValueError, "differs"):
            self.compare(x, self.lane("a", "aarch64"))

    def test_cannot_compare_one_architecture_twice(self):
        x = self.lane("x", "x86_64")
        with self.assertRaisesRegex(ValueError, "architecture"):
            self.compare(x, x)

    def test_missing_case_or_wrong_commit_never_confirms(self):
        x = self.lane("x", "x86_64")
        self.report["cases"].pop()
        with self.assertRaisesRegex(ValueError, "missing profile vectors"):
            self.compare(x, self.lane("a", "aarch64"))
        self.report["commit"] = "b" * 40
        with self.assertRaisesRegex(ValueError, "wrong or failed profile report"):
            self.compare(x, self.lane("a", "aarch64"))

    def test_transaction_receipt_cannot_be_used_as_scalar_consensus_proof(self):
        self.report["profile"] = c.TRANSACTION_PROFILE
        x, arm = self.lane("x", "x86_64"), self.lane("a", "aarch64")
        transaction = c.compare(x, arm, self.commit, self.rust, self.ids, c.TRANSACTION_PROFILE)
        self.assertEqual(transaction["profile"], c.TRANSACTION_PROFILE)
        self.assertFalse(transaction["stable_release_verified"])
        with self.assertRaisesRegex(ValueError, "wrong or failed profile report"):
            self.compare(x, arm)

    def test_duplicate_json_keys_are_rejected(self):
        path = self.root / "bad"
        path.write_text('{"schema": 1, "schema": 2}', encoding="ascii")
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            c.read(path)


if __name__ == "__main__":
    unittest.main()
