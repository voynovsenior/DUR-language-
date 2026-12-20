"""Protect the distinction between floating syntax and width admission."""
import unittest

from floating_token_oracle215 import admitted_spelling, cases, spellings


class FloatTokenOracleTests(unittest.TestCase):
    def test_fraction_exponent_and_ascii_rules(self):
        for spelling in ("01.2", "0E-03", "8.0e+1", "-0.0"):
            self.assertTrue(admitted_spelling(spelling), spelling)
        for spelling in ("1", "1.", ".2", "1.e0", "+1.0", "1..2", "1e", "1e+",
                         "١.٠", "1e2_0", "1.0 f", "1 /* gap */ .5", "--1e0"):
            self.assertFalse(admitted_spelling(spelling), spelling)

    def test_range_controls_do_not_change_spelling_classification(self):
        self.assertTrue(admitted_spelling("3.5e38"))
        fixtures = {(width, spelling): accepted for width, spelling, accepted in cases()}
        self.assertFalse(fixtures["float32", "3.5e38"])
        self.assertTrue(fixtures["float64", "3.5e38"])
        self.assertEqual(len(fixtures), len(cases()))
        self.assertEqual(len(spellings()), len(set(spellings())))
        self.assertGreater(sum(admitted_spelling(x) for x in spellings()), 60)


if __name__ == "__main__":
    unittest.main()
