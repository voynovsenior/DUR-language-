import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import verify_typed_boolean_equivalence as v


def wire(rows, n=1, name="proof"):
    sig = "".join(f" p{i}:bool" for i in range(n))
    parts = {
        name: f"fn {name} 0 1 bool{sig}\n{rows}ret\nend\n",
        "main": "fn main 2 3 i64\nconst 0\nret\nend\n",
    }
    return ("DURIR 8 i64-bool-checked\n" + "".join(parts[k] for k in sorted(parts))).encode()


class BoolProof(unittest.TestCase):
    def test_double_not_and_equality_true(self):
        lhs = wire("arg 0\nnot\nnot\n")
        rhs = wire("arg 0\nbool true\neq\n")
        result = v.compare(lhs, rhs, "proof")
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["checked_inputs"], 2)

    def test_xor_and_inequality_commute(self):
        lhs = wire("arg 0\narg 1\nne\n", 2)
        rhs = wire("arg 1\narg 0\neq\nnot\n", 2)
        self.assertEqual(v.compare(lhs, rhs, "proof")["checked_inputs"], 4)
        self.assertEqual(v.compare(lhs, rhs, "proof")["status"], "VERIFIED")

    def test_exhaustive_full_domain(self):
        lhs = wire("arg 7\n", 8)
        rhs = wire("arg 7\nnot\nnot\n", 8)
        self.assertEqual(v.compare(lhs, rhs, "proof")["checked_inputs"], 256)
        self.assertEqual(v.compare(lhs, rhs, "proof")["status"], "VERIFIED")
        changed = v.compare(lhs, wire("arg 6\n", 8), "proof")
        self.assertEqual(changed["status"], "FAILED")
        self.assertNotEqual(changed["counterexample"]["before"], changed["counterexample"]["after"])

    def test_nullary(self):
        r = v.compare(wire("bool false\n", 0), wire("bool true\nnot\n", 0), "proof")
        self.assertEqual((r["status"], r["checked_inputs"]), ("VERIFIED", 1))

    def test_refusals(self):
        good = wire("arg 0\n")
        for bad in [
            good.replace(b"DURIR 8", b"DURIR 7"), good.rstrip(),
            good.replace(b"p0:bool", b"p0:i64"),
            good.replace(b"arg 0", b"arg 00"),
            good.replace(b"arg 0", b"arg 1"),
            good.replace(b"arg 0", b"arg 0\narg 0"),
            good.replace(b"arg 0", b"not"),
            good.replace(b"arg 0", b"const 0"),
            good.replace(b"arg 0", b"call 0"),
            good.replace(b"arg 0", b"arg 0\nbrfalse 4"),
            good.replace(b"const 0", b"const 1"),
            good.replace(b"0 1 bool", b"00 1 bool"),
            good.replace(b"0 1 bool", b"0 65537 bool"),
            good.replace(b"arg 0", b"arg 0\nret"),
            good.replace(b"p0:bool", b"p0:bool p0:bool"),
            wire("arg 0\n", 9),
            wire("arg 0\n"+"not\n"*256),
            good+b"\n",
        ]:
            with self.subTest(bad=bad[:100]):
                self.assertEqual(v.compare(good, bad, "proof")["status"], "UNSUPPORTED")

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"), "actual compiler gate")
    def test_real_compiler_wire_and_cli(self):
        compiler = os.environ["GENESIS_SENTINEL_DUR"]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            for name, expr in [("before", "!(a==b)"), ("after", "a!=b"),
                               ("mutant", "a==b")]:
                source = p/(name+".dur")
                source.write_text(f"bool proof(bool a,bool b){{return {expr};}} int main(){{return 0;}}")
                wirefile = p/(name+".durir")
                subprocess.run([compiler, "typed", "ir", str(source), "--out", str(wirefile)],
                               check=True, capture_output=True, timeout=10)
            r = v.compare_files(p/"before.durir", p/"after.durir", "proof")
            self.assertEqual((r["status"], r["checked_inputs"]), ("VERIFIED", 4))
            r = v.compare_files(p/"before.durir", p/"mutant.durir", "proof")
            self.assertEqual(r["status"], "FAILED")
