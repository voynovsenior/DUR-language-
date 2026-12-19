import unittest

import core_acceptance214 as profile


class TransactionalVectorContracts(unittest.TestCase):
    def test_inventory(self):
        cases = profile.load_vectors()
        self.assertEqual(len(cases), 9)
        self.assertEqual(tuple(case["id"] for case in cases), profile.REQUIRED_TX)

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
