"""Check that the generated values distinguish the documented grouping."""
import unittest

import integer_precedence_oracle215 as oracle


class IntegerPrecedenceOracleTests(unittest.TestCase):
    def test_mixed_precedence_and_equal_level_associativity(self):
        self.assertEqual(oracle.grouping("left", "add", 5, 0, 1), (10, 6))
        self.assertEqual(oracle.grouping("sub", "sub", 9, 5, 2), (2, 6))
        self.assertEqual(oracle.grouping("or", "xor", 2, 1, 3), (2, 0))
        self.assertEqual(oracle.grouping("add", "mul", 3, 5, 2), (13, 16))
        self.assertEqual(oracle.grouping("sub", "div", 6, 8, 2), (2, -1))

    def test_every_reported_witness_distinguishes_two_valid_groupings(self):
        cases = oracle.discriminators(oracle.SEED)
        self.assertEqual(cases, oracle.discriminators(oracle.SEED))
        self.assertEqual(len(cases), 279)
        self.assertEqual(len({case.function() for case in cases}), 93)
        self.assertTrue(all(case.value != case.alternate for case in cases))
        self.assertTrue(any(case.op1 == "right" and case.op2 == "right" for case in cases))
        self.assertFalse(any(case.op1 == "and" and case.op2 == "and" for case in cases))


if __name__ == "__main__":
    unittest.main()
