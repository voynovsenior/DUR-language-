import unittest

import wide_decimal_oracle215 as oracle


class WideDecimalModel(unittest.TestCase):
    def test_exact_width_and_canonical_spelling(self):
        for kind, (lo, hi) in oracle.TYPES.items():
            for n in (lo, hi, 0, 1):
                self.assertEqual(oracle.parse_expected(kind, str(n)), str(n))
            for bad in (str(lo - 1), str(hi + 1), "-0", "+1", "01", " 2", "１", "1\0"):
                self.assertEqual(oracle.parse_expected(kind, bad), oracle.NONE)

    def test_both_directions_cover_each_width_and_fit_a_compiler_batch(self):
        rows = list(oracle.cases())
        for kind in oracle.TYPES:
            with self.subTest(kind=kind):
                typed = [row for row in rows if row[0] == kind]
                self.assertTrue(any(op == "format" and value == str(oracle.TYPES[kind][1])
                                    for _, op, value, _ in typed))
                self.assertTrue(any(op == "parse" and result == oracle.NONE
                                    for _, op, _, result in typed))
        self.assertLessEqual(len(rows), oracle.CHUNK * 32)
        self.assertEqual(oracle.quoted("1\0"), '"1\\u{0}"')


if __name__ == "__main__":
    unittest.main()
