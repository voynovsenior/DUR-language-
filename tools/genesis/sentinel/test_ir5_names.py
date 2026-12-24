"""IR5 identifier boundary is independent of arithmetic template proof."""
import base64
from pathlib import Path
import unittest

import sentinel

FIX = Path(__file__).parent / "fixtures"
IR = (FIX / "divrem.durir").read_bytes()
OBJECT = base64.b64decode((FIX / "divrem.macho.b64").read_bytes())


class IR5IdentifierBoundary(unittest.TestCase):
    def assert_rejected_names(self, ir):
        report = sentinel.check(ir, OBJECT, "quotient")
        self.assertEqual(report["status"], "UNVERIFIED", report)
        self.assertIn("names", report["reason"])
        self.assertNotIn("proof_kind", report)

    def test_reserved_names_in_selected_and_unselected_parameters(self):
        for name in sorted(sentinel.IR5_RESERVED | {"main"}):
            encoded = name.encode("ascii")
            with self.subTest(name=name):
                self.assert_rejected_names(IR.replace(b"36 41 a b", b"36 41 "+encoded+b" b"))
                self.assert_rejected_names(IR.replace(b"82 87 a b", b"82 87 a "+encoded))

    def test_reserved_other_function_names(self):
        for name in [b"return", b"sha256", b"wrapping_add", b"uint64", b"text_concat"]:
            with self.subTest(name=name):
                self.assert_rejected_names(IR.replace(b"fn remainder", b"fn "+name))

    def test_safe_parameter_rename_slot_semantics_only(self):
        source_independent = IR.replace(b"36 41 a b", b"36 41 _p0 x2")
        report = sentinel.check(source_independent, OBJECT, "quotient")
        self.assertEqual(report["status"], "VERIFIED_LEAF", report)
        self.assertNotEqual(report["ir_sha256"], sentinel.check(IR, OBJECT, "quotient")["ir_sha256"])
        self.assertNotIn("source_ir_match", report)


if __name__ == "__main__":
    unittest.main()
