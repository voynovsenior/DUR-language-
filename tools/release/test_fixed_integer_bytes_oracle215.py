"""Check the shape and independent expectations of the fixed-byte oracle."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import fixed_integer_bytes_oracle215 as oracle


class FixedIntegerBytesOracleTests(unittest.TestCase):
    def test_seeded_words_cover_both_signed_and_order_boundaries(self):
        words, wrong_sizes = oracle.inputs(oracle.SEED)
        self.assertEqual(len(words), 84)
        self.assertEqual((words, wrong_sizes), oracle.inputs(oracle.SEED))
        self.assertEqual({len(data) for data in wrong_sizes}, set(range(65)) - {8})
        self.assertTrue(all(len(data) == 8 for data in words))
        checks = oracle.positive_cases([bytes.fromhex("8000000000000000")])
        self.assertEqual(len(checks), 10)
        self.assertIn("i64_from_be(b)!=-9223372036854775808", checks[2])
        self.assertIn("i64_from_le(b)!=128", checks[7])
        self.assertIn("uint64 expected=9223372036854775808", checks[4])
        self.assertIn("uint64 expected=128", checks[9])

    def test_real_binaries_are_bounded_and_keep_distinct_result_types(self):
        words, lengths = oracle.inputs(oracle.SEED)
        positive = oracle.positive_cases(words)
        recovery = oracle.negative_cases(lengths)
        with TemporaryDirectory() as work:
            folder = Path(work)
            checks = list(oracle.check_programs(folder, positive, 1))
            rejects = list(oracle.check_programs(folder, recovery, 1 + len(positive)))
            traps = list(oracle.trap_programs(folder))
            self.assertLessEqual(len(checks + rejects + traps), 64)
            self.assertLess(max(path.stat().st_size for path, *_ in checks + rejects), 65536)
            self.assertIn("return -1;", checks[0][0].read_text())
            self.assertIn(f"return -{len(positive) + 1};", rejects[0][0].read_text())
            self.assertEqual({(code, out) for _, code, out, _ in checks + rejects}, {(0, "42\n")})
            self.assertEqual({(code, out) for _, code, out, _ in traps}, {(1, "")})


if __name__ == "__main__":
    unittest.main()
