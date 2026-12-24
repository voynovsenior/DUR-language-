import os
from pathlib import Path
import tempfile
import unittest

import verify_typed_i64_smt as smt

Z3=os.environ.get("GENESIS_SENTINEL_Z3_LIBRARY")
DUR=os.environ.get("GENESIS_SENTINEL_DUR")
FIX=Path(__file__).parent/"fixtures"

def ir(expr,n=2):
    return ("DURIR 8 i64-bool-checked\nfn f 0 1 i64"+
            "".join(f" a{i}:i64" for i in range(n))+"\n"+expr+
            "\nret\nend\nfn main 1 2 i64\nconst 0\nret\nend\n").encode()

class SmtTests(unittest.TestCase):
    def compare(self,a,b,n=2,**kw):
        return smt.compare(ir(a,n),ir(b,n),"f",library=Z3,dur=DUR,timeout=5000,**kw)

    @unittest.skipUnless(Z3,"explicit pinned Z3 path required")
    def test_equivalent(self):
        for a,b,n in [
            ("arg 0\narg 1\nadd","arg 1\narg 0\nadd",2),
            ("arg 0\narg 1\nmul","arg 1\narg 0\nmul",2),
            ("arg 0\nconst 2\nmul","arg 0\narg 0\nadd",1),
            ("arg 0\nconst 1\nshl","arg 0\narg 0\nadd",1),
            ("arg 0\nconst -1\ndiv","arg 0\nneg",1),
            ("arg 0\nconst 1\nrem","const 0",1),
            ("arg 0\narg 1\nbitand\nbitnot","arg 0\nbitnot\narg 1\nbitnot\nbitor",2),
            ("arg 0\narg 1\nbitor\nbitnot","arg 0\nbitnot\narg 1\nbitnot\nbitand",2),
            ("arg 0\narg 1\nbitxor","arg 1\narg 0\nbitxor",2),
            ("arg 0\nconst 0\nshr","arg 0",1),
            ("arg 0\nconst 0\nsub","arg 0",1),
        ]:
            with self.subTest(a=a,b=b):
                r=self.compare(a,b,n)
                self.assertEqual(r["status"],"SOLVER_UNSAT_EQUIVALENT",r)

    @unittest.skipUnless(Z3 and DUR,"explicit pinned Z3 and actual VM required")
    def test_mutations(self):
        for a,b,n in [
            ("arg 0\nconst 2\nmul","arg 0\nconst 2\nadd",1),
            ("arg 0\narg 1\ndiv","arg 0\narg 1\nrem",2),
            ("arg 0\narg 1\nshl","arg 0\narg 1\nshr",2),
            ("arg 0\narg 1\nbitand","arg 0\narg 1\nbitor",2),
            ("const 1\nconst 0\ndiv\nconst -9223372036854775808\nneg\nadd",
             "const -9223372036854775808\nneg\nconst 1\nconst 0\ndiv\nadd",0),
            ("const 1\nconst 64\nshl","const 9223372036854775807\nconst 1\nadd",0),
            ("const -9223372036854775808\nconst -1\nrem","const 0",0),
            ("arg 0\nconst 1\nshl","arg 0\nconst 2\nshl",1),
        ]:
            with self.subTest(a=a,b=b):
                r=self.compare(a,b,n)
                self.assertEqual(r["status"],"CHECKED_COUNTEREXAMPLE",r)

    @unittest.skipUnless(Z3,"explicit pinned Z3 required")
    def test_closed(self):
        for a,b in [
            ("const -5\nconst 2\ndiv","const -2"),
            ("const -5\nconst 2\nrem","const -1"),
            ("const -5\nconst 1\nshr","const -3"),
            ("const -1\nconst 63\nshl","const -9223372036854775808"),
            ("const 0\nconst 63\nshl","const 0"),
            ("const 1\nconst 63\nshl","const 9223372036854775807\nconst 1\nadd"),
            ("const 1\nconst -1\nshr","const 1\nconst 64\nshr"),
            ("const -9223372036854775808\nneg","const -9223372036854775808\nconst -1\ndiv"),
            ("const -9223372036854775808\nconst 1\nsub","const -9223372036854775808\nconst -1\nrem"),
            ("const 0\nconst 0\ndiv","const 1\nconst 0\nrem"),
            ("const -1\nbitnot","const 0"),
            ("const -1\nconst 7\nbitand","const 7"),
            ("const -1\nconst 7\nbitxor","const -8"),
        ]:
            with self.subTest(a=a,b=b):
                r=self.compare(a,b,0)
                self.assertEqual(r["status"],"SOLVER_UNSAT_EQUIVALENT",r)

    @unittest.skipUnless(Z3 and DUR,"explicit pinned Z3 and actual VM required")
    def test_compiler_fixtures(self):
        import subprocess
        for name in ("before","equivalent","mutant"):
            p=FIX/f"typed-smt-{name}.dur"
            self.assertEqual(subprocess.check_output([DUR,"typed","ir",str(p)]),p.with_suffix(".durir").read_bytes())
        a=FIX/"typed-smt-before.durir"
        for name,status in [("equivalent","SOLVER_UNSAT_EQUIVALENT"),("mutant","CHECKED_COUNTEREXAMPLE")]:
            r=smt.compare_files(a,FIX/f"typed-smt-{name}.durir","f",library=Z3,dur=DUR)
            self.assertEqual(r["status"],status,r)

    @unittest.skipUnless(Z3,"explicit pinned Z3 required")
    def test_sat_without_vm_is_unknown(self):
        r=smt.compare(ir("const 1",0),ir("const 2",0),"f",library=Z3)
        self.assertEqual(r["status"],"UNKNOWN")

    def test_fail_closed(self):
        a=ir("const 1",0)
        for b in [ir("const 1",1),ir("arg 0",0),ir("const 1\nlocal 0",0),
                  ir("const 1",5),ir("const 1\n"+"neg\n"*129+"neg",0),a.replace(b"DURIR 8",b"DURIR 7")]:
            self.assertEqual(smt.compare(a,b,"f")["status"],"UNKNOWN")
        self.assertEqual(smt.compare(a,a,"f",timeout=0)["status"],"UNKNOWN")
        with tempfile.TemporaryDirectory() as tmp:
            lib=Path(tmp)/"wrong.so"; lib.write_bytes(b"not z3")
            self.assertEqual(smt.compare(a,a,"f",library=lib)["status"],"UNKNOWN")
