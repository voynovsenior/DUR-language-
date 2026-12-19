import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import consensus214 as runner


class ConsensusVectors(unittest.TestCase):
    def test_exact_case_inventory(self):
        doc = runner.load_vectors()
        self.assertEqual(len(doc["vm_cases"]), 17)
        self.assertEqual(len(doc["ledger_cases"]), 13)
        self.assertEqual(doc["vm_profile"]["trap_codes"], {
            "fuel_exhausted": 1, "integer_overflow": 2, "division_by_zero": 3,
        })
        ids = runner.REQUIRED_VM_IDS + runner.REQUIRED_LEDGER_IDS
        self.assertEqual(len(set(ids)), len(ids))

    def test_need_genuine_numeric_or_boolean_types(self):
        self.assertNotEqual(runner.canonical({"fuel_used": True}),
                            runner.canonical({"fuel_used": 1}))
        for raw in (b'{"trap":1,"trap":3}', b'{"value":NaN}'):
            with self.assertRaises(ValueError):
                runner.parse(raw)

    def test_reports_keep_wrong_outcome_wrong(self):
        case = runner.load_vectors()["vm_cases"][0]
        self.assertTrue(runner.record(case, lambda: case["expected"])["passed"])
        self.assertFalse(runner.record(case, lambda: {"exit": 0})["passed"])

    def test_rejects_noncanonical_fixture_hex(self):
        for value in ("0", "AA", "00\n", "ff" * 2):
            with self.assertRaises(ValueError):
                runner.wire(value, 1)

    def test_ledger_vector_cannot_expect_a_partially_published_error(self):
        doc = runner.load_vectors()
        case = next(c for c in doc["ledger_cases"] if c["id"] == "ledger-rollback-on-overflow")
        for changed in ({"state_out_hex": case["state_hex"]}, {"state_in_hex_after": "00"}):
            with self.assertRaises(ValueError):
                runner.validate_ledger({**case, "expected": {**case["expected"], **changed}})

    def test_unexpected_vm_fields_do_not_enter_report(self):
        case = runner.load_vectors()["vm_cases"][0]
        expected = case["expected"]
        result = {**expected["result"], "private_path": "/host/not-in-evidence"}
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            with patch.object(runner, "invoke", return_value={**expected, "result": result}):
                report = runner.record(case, lambda: runner.vm_case(case, "dur", path, {}))
        self.assertEqual(report["observed"]["error"], "invalid_vm_contract")
        self.assertFalse(report["passed"])
        self.assertNotIn("private_path", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
