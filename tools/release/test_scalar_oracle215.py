from collections import Counter
import unittest

from scalar_oracle215 import GROUPS, MAX, MIN, oracle, source, vectors


class ScalarOracleTest(unittest.TestCase):
    def test_exact_signed_boundaries_and_errors(self):
        for op, a, b, expected in (
            ("add", MAX, 1, None), ("sub", MIN, 1, None), ("mul", MIN, -1, None),
            ("div", -17, 5, -3), ("div", 17, -5, -3), ("div", MIN, -1, None),
            ("rem", -17, 5, -2), ("rem", 17, -5, 2), ("rem", MIN, -1, None),
            ("div", 0, 0, None), ("rem", 0, 0, None),
            ("left", -1, 63, MIN), ("left", 1, 63, None), ("left", 0, 64, None),
            ("right", -3, 1, -2), ("right", MIN, 63, -1), ("right", 0, -1, None),
            ("and", -1, MIN, MIN), ("xor", -1, MIN, MAX), ("or", MIN, MAX, -1),
            ("wrapping_add", MAX, 1, MIN), ("wrapping_sub", MIN, 1, MAX),
            ("wrapping_mul", MAX, 2, -2), ("wrapping_mul", MIN, -1, MIN),
        ):
            with self.subTest(op=op, a=a, b=b):
                self.assertEqual(oracle(op, a, b), expected)

    def test_seed_and_native_profiles_have_the_same_cases(self):
        base = vectors(215, 192, False)
        self.assertEqual(base, vectors(215, 192, False))
        self.assertNotEqual(base, vectors(216, 192, False))
        extra = vectors(215, 256, True)
        self.assertEqual(len(extra), 256)
        self.assertEqual(set(Counter(v.op for v in base)), set(GROUPS))
        self.assertEqual(len({v.op for v in extra}), 13)
        for fallback in (False, True):
            text = source(extra, fallback)
            self.assertEqual(text.count("){return -"), 256)
            self.assertEqual("OutsideScalarIr" in text, fallback)
            self.assertLess(len(text.encode("utf-8")), 65_536)


if __name__ == "__main__":
    unittest.main()
