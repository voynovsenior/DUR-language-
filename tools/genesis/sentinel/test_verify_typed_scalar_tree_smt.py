import hashlib
import os
from unittest.mock import patch
from pathlib import Path
import tempfile
import subprocess
import unittest

import verify_typed_scalar_tree_smt as smt

Z3=os.environ.get("GENESIS_SENTINEL_Z3_LIBRARY")
DUR=os.environ.get("GENESIS_SENTINEL_DUR")
FIX=Path(__file__).parent/"fixtures"


@unittest.skipUnless(Z3 and DUR,"explicit pinned Z3 and actual VM/compiler required")
class NativeTree(unittest.TestCase):
    def lower(self,signature,body):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.dur"
            p.write_text(signature+" { "+body+" }\nint main() { return 0; }\n")
            return subprocess.check_output([DUR,"typed","ir",str(p)])

    def pair(self,sig,a,b,status):
        l=self.lower(sig,a); r=self.lower(sig,b)
        result=smt.compare(l,r,"f",dur=DUR,library=Z3,timeout=5000)
        self.assertEqual(result["status"],status,result)
        return result

    def test_equivalent_selected_arms(self):
        for sig,a,b in [
            ("int f(int x, int y, bool a)","if (a) { return x/y; } else { return x+1; }",
             "if (!a) { return x+1; } else { return x/y; }"),
            ("int f(int x)","if (x<0) { return 1; } else { return 2; }",
             "if (x<=-1) { return 1; } else { return 2; }"),
            ("bool f(int x, int y)","if (x<y) { return true; } else { return false; }",
             "return y>x;"),
            ("bool f(bool x, bool y)","return x && y;","return !(!x || !y);"),
            ("bool f(bool x, bool y)","if (x==y) { return true; } else { return false; }",
             "return !(x!=y);"),
            ("int f(int x, int y)","if (x==0) { return 0; } else { return y/x; }",
             "if (x!=0) { return y/x; } else { return 0; }"),
            ("int f(int x, int y, bool a)","if (a) { return x+y; } else { return x*y; }",
             "if (a) { return y+x; } else { return y*x; }"),
            ("bool f(int x)","if (x>=0) { return true; } else { return false; }","return x>=0;"),
        ]:
            with self.subTest(a=a,b=b):
                self.pair(sig,a,b,"SOLVER_UNSAT_EQUIVALENT")

    def test_mutated_selected_traps(self):
        cases=[
            ("bool f(int x, int y, bool a)","return a && x/y>0;","return x/y>0 && a;"),
            ("bool f(int x, int y, bool a)","return a || x/y>0;","return x/y>0 || a;"),
            ("int f(int x, int y, bool a)","if (a) { return x/y; } else { return 0; }",
             "if (a) { return 0; } else { return x/y; }"),
            ("int f(int x)","if (x<0) { return 1; } else { return 0; }",
             "if (x>0) { return 1; } else { return 0; }"),
            ("bool f(bool a, bool b)","return a && b;","return a || b;"),
            ("int f(bool a)","if (a) { return 1/0; } else { return 1<<64; }",
             "if (a) { return 1<<64; } else { return 1/0; }"),
            ("int f(int x, bool a)","if (x/0>0) { return 1<<64; } else { return 0; }",
             "if (a) { return 1<<64; } else { return x/0; }"),
            ("int f(bool a)","if (a) { return (1/0) + (1<<64); } else { return 0; }",
             "if (a) { return (1<<64)+(1/0); } else { return 0; }"),
        ]
        for sig,a,b in cases:
            with self.subTest(a=a,b=b):
                report=self.pair(sig,a,b,"CHECKED_COUNTEREXAMPLE")
                self.assertNotEqual(report["before"],report["after"])
                self.assertEqual(report["vm_sha256"],hashlib.sha256(Path(DUR).read_bytes()).hexdigest())

    def test_fixture_replay(self):
        for name in ("before","equivalent","mutant"):
            p=FIX/f"typed-smt-tree-{name}.dur"
            self.assertEqual(subprocess.check_output([DUR,"typed","ir",str(p)]),p.with_suffix(".durir").read_bytes())
        a=FIX/"typed-smt-tree-before.durir"
        for name,status in [("equivalent","SOLVER_UNSAT_EQUIVALENT"),("mutant","CHECKED_COUNTEREXAMPLE")]:
            r=smt.compare_files(a,FIX/f"typed-smt-tree-{name}.durir","f",library=Z3,dur=DUR)
            self.assertEqual(r["status"],status,r)
        r=smt.compare_files(a,FIX/"typed-smt-tree-mutant.durir","f",library=Z3)
        self.assertEqual(r["status"],"UNKNOWN")


class Refusal(unittest.TestCase):
    def test_malformed_trees(self):
        a=(FIX/"typed-smt-tree-before.durir").read_bytes()
        for b in [a.replace(b"brfalse 12",b"brfalse 0"),a.replace(b"brfalse 12",b"brfalse 2"),
                  a.replace(b"brfalse 12",b"brfalse 99"),a.replace(b"arg 2",b"arg 0"),
                  a.replace(b"bool true",b"const 1"),a.replace(b"arg 2",b"arg 3"),
                  a.replace(b"div",b"call f 3"),a.replace(b"div",b"local 0"),
                  a.replace(b"bool false\nret\nend",b"bool false\nend"),
                  a.replace(b"enabled:bool",b"enabled:i64"),a.replace(b"bool true",b"bool True"),
                  a.replace(b"fn f",b"fn main"),a.replace(b"ret\nend",b"ret\nconst 0\nend")]:
            with self.subTest(b=b):
                self.assertEqual(smt.compare(a,b,"f")["status"],"UNKNOWN")
        self.assertEqual(smt.compare(a,a,"f",timeout=0)["status"],"UNKNOWN")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.so"; p.write_bytes(b"not z3")
            self.assertEqual(smt.compare(a,a,"f",library=p)["status"],"UNKNOWN")


class ReceiptBoundary(unittest.TestCase):
    def test_bad_vm_json_refused(self):
        for result in (b'null', b'[]', b'{"profile":"genesis-typed-vm-v1","outcome":"returned","value":null}', b'{"profile":"genesis-typed-vm-v1","outcome":"trapped","trap":42}'):
            with self.subTest(result=result), patch.object(smt.pin,"bounded_run",return_value=(0,result)):
                with self.assertRaises(smt.sentinel.Unknown):
                    smt.vm_outcome(b"unused",b"fixture","f",[],"bool")

    def test_nonbytes_are_refused(self):
        for wire in (None, 42, "not bytes", bytearray(b"abc")):
            with self.subTest(wire=wire):
                self.assertEqual(smt.compare(wire,wire,"f")["status"],"UNKNOWN")
