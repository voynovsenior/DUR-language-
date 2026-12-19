from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import core_acceptance214 as profile
import transaction_source214 as source


class TransactionalVectorContracts(unittest.TestCase):
    def test_inventory(self):
        cases = profile.load_vectors()
        self.assertEqual(len(cases), 9)
        self.assertEqual(tuple(case["id"] for case in cases), profile.WIRE_CASES)
        source_cases = source.vectors()
        self.assertEqual(tuple(case["id"] for case in source_cases), source.SOURCE_IDS)
        self.assertEqual(len(set(profile.REQUIRED_TX)), len(cases) + len(source_cases))
        for test in source_cases:
            for step in test["steps"]:
                profile.expected_struct(step["expected"], step["fuel"])

    def test_source_reference_keeps_i64_bytes_exact(self):
        replay = source.vectors()[0]["steps"]
        first, second = (v["expected"] for v in replay)
        self.assertEqual(first["input_hex_after"], "4433533102000000ffffffffffffff7fffffffffffffffff")
        self.assertEqual(first["output_hex_after"], second["input_hex_after"])
        self.assertEqual(second["output_hex_after"], "4433533102000000fdffffffffffff7fffffffffffffffff")
        self.assertEqual(second["result"]["value"], 9223372036854775805)

    def test_absent_command_does_not_count_as_invalid_source(self):
        case = next(c for c in source.vectors() if c["id"] == "tx-source-invalid-param-type")
        with tempfile.TemporaryDirectory() as work:
            missing = subprocess.CompletedProcess([], 1, b"", b"DUR: usage: dur check FILE.dur\n")
            with mock.patch.object(source.subprocess, "run", return_value=missing):
                actual = source.observed(case, "dur", Path(work), {}, None)
        self.assertNotEqual(case["expected"], actual)
        self.assertEqual(actual["check"], "unexpected-cli-result")
        self.assertEqual(actual["build"], "unexpected-cli-result")


    def test_expected_rollback_has_exact_numbers(self):
        cases = {case["id"]: case["expected"] for case in profile.load_vectors()}
        case = cases["tx-fuel-before-return-rolls-back"]
        self.assertIsNone(case["output_hex_after"])
        self.assertEqual(case["result"], {
            "profile": "dur3-transaction-v1", "outcome": "rolled_back",
            "trap": 1, "pc": 4, "offset": 40, "fuel_used": 4,
        })

    def test_unknown_command_not_counted_as_rejection(self):
        self.assertEqual(profile.normalize_rejection(b"DUR: usage: dur run-dur3-v1 PROGRAM INPUT OUTPUT\n"),
                         "unexpected-diagnostic")

    def test_expected_observation_rejects_noncanonical_shape(self):
        case = profile.load_vectors()[0]
        expected = case["expected"]
        with self.assertRaises(ValueError):
            profile.expected_struct({**expected, "result": {**expected["result"], "fuel_used": True}}, case["fuel"])
        with self.assertRaises(ValueError):
            profile.expected_struct({**expected, "result": {**expected["result"], "host": "not in report"}}, case["fuel"])


if __name__ == "__main__":
    unittest.main()
