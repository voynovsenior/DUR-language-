"""L4 IR8 closed total constant proof: exact values, faults and real VM."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import verify_ir_equivalence as l4
from test_verify_typed_i64_equivalence import leaf

MIN=-(1<<63)
MAX=(1<<63)-1

class CheckedConstants(unittest.TestCase):
    def proof(self,before,after,status="VERIFIED_EQUIVALENT"):
        r=l4.compare(before,after,"f",checked_constants=True)
        self.assertEqual(r["status"],status,r)
        if status=="VERIFIED_EQUIVALENT":
            self.assertEqual(r["profile"],l4.CONSTANT_PROFILE)
            self.assertEqual(r["proof_kind"],"ordered-checked-constants-and-identities")
        return r

    def test_exact_closed_values_and_composition(self):
        for op,a,b,v in [
            ("add",40,2,42),("sub",-40,2,-42),("mul",-6,7,-42),
            ("div",-43,2,-21),("div",43,-2,-21),("div",-43,-2,21),
            ("rem",-43,2,-1),("rem",43,-2,1),("rem",-43,-2,-1),
            ("div",MIN,1,MIN),("rem",MIN,1,0),
            ("bitand",-1,42,42),("bitor",MIN,42,MIN+42),("bitxor",-1,42,-43),
            ("shl",-1,63,MIN),("shr",MIN,63,-1),("shr",MAX,63,0),
        ]:
            with self.subTest(op=op,a=a,b=b):
                r=self.proof(leaf([f"const {a}",f"const {b}",op]),leaf([f"const {v}"]))
                self.assertEqual(r["before_rewrites"],{"fold-"+op:1})
                self.proof(leaf([f"const {a}",f"const {b}",op]),leaf([f"const {v+1 if v<MAX else v-1}"]),"UNKNOWN")
        self.proof(leaf(["const 42","neg"]),leaf(["const -42"]))
        self.proof(leaf(["const 42","bitnot"]),leaf(["const -43"]))
        a=leaf(["arg 0","const 4","const 4","sub","add","const 2","const 3","mul","const 6","div","mul"])
        b=leaf(["arg 0"])
        r=self.proof(a,b)
        self.assertEqual(r["normal_form_operations"],1)
        self.assertEqual(l4.compare(a,b,"f")["status"],"UNKNOWN")

    def test_faulting_subtrees_never_fold_or_disappear(self):
        for rows in [
            [f"const {MAX}","const 1","add"],
            [f"const {MIN}","const 1","sub"],
            [f"const {MIN}","neg"],
            [f"const {MAX}","const 2","mul"],
            ["const 1","const 0","div"],
            ["const 1","const 0","rem"],
            [f"const {MIN}","const -1","div"],
            [f"const {MIN}","const -1","rem"],
            ["const 1","const 64","shl"],
            ["const 1","const -1","shr"],
            ["const 1","const 63","shl"],
        ]:
            with self.subTest(rows=rows):
                same=self.proof(leaf(rows),leaf(rows))
                self.assertEqual(same["before_rewrites"],{})
                self.proof(leaf(rows+["const 0","mul"]),leaf(["const 0"]),"UNKNOWN")
        left=["const 1","const 0","div"]
        right=[f"const {MAX}","const 1","add"]
        self.proof(leaf(left+right+["add"]),leaf(right+left+["add"]),"UNKNOWN")

    def test_scope_and_nonconstant_operations(self):
        self.proof(leaf(["arg 0","const 0","mul"]),leaf(["const 0"]),"UNKNOWN")
        self.proof(leaf(["arg 0","arg 1","add"],2),leaf(["arg 1","arg 0","add"],2),"UNKNOWN")
        legacy=b"DURIR 1 i64-checked\nfn f 0 1 a\narg 0\nend\nfn main 2 3\nconst 0\nend\n"
        self.proof(legacy,legacy,"UNKNOWN")
        self.proof(leaf(["arg 0"]),legacy,"UNKNOWN")

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"actual compiler gate")
    def test_every_closed_operation_against_real_vm(self):
        cli=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        vals=[MIN,-43,-1,0,1,2,63,64,MAX]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.durir"
            cases=[(op,a,b) for op in sorted(l4.BINARY) for a,b in itertools.product(vals,repeat=2)]
            cases+=[(op,a,None) for op in sorted(l4.UNARY) for a in vals]
            for op,a,b in cases:
                rows=[f"const {a}"]+([] if b is None else [f"const {b}"])+[op]
                p.write_bytes(leaf(rows,0))
                cp=subprocess.run([cli,"typed","run",p,"--function","f"],capture_output=True,timeout=10)
                r=json.loads(cp.stdout)
                got=l4.checked_constant(op,a,b)
                with self.subTest(op=op,a=a,b=b):
                    if got is None:
                        self.assertIn((r.get("trap") or {}).get("kind"),
                                      ("overflow","division_by_zero","invalid_shift"),r)
                    else:
                        self.assertEqual(r.get("value"),{"int":str(got)},r)
            self.assertEqual(len(cases),828)

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"actual compiler gate")
    def test_actual_compiler_replay_and_cli(self):
        cli=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            a,b=d/"a.dur",d/"b.dur"
            a.write_text("int f(int x){return (x + (3*7-21)) * ((12/4)-2);} int main(){return 0;}")
            b.write_text("int f(int x){return x;} int main(){return 0;}")
            ai,bi=a.with_suffix(".durir"),b.with_suffix(".durir")
            for src,ir in [(a,ai),(b,bi)]:
                subprocess.run([cli,"typed","ir",src,"--out",ir],check=True,capture_output=True,timeout=10)
            r=l4.compare_files(ai,bi,"f",cli,a,b,checked_constants=True)
            self.assertEqual((r["status"],r["source_replay_match"],r["profile"]),("VERIFIED_EQUIVALENT",True,l4.CONSTANT_PROFILE),r)
            cp=subprocess.run([sys.executable,l4.__file__,ai,bi,"f","--checked-constants","--dur",cli,"--before-source",a,"--after-source",b],capture_output=True,timeout=30)
            self.assertEqual(cp.returncode,0,cp.stderr)
            mismatch=l4.compare_files(ai,bi,"f",cli,b,b,checked_constants=True)
            self.assertEqual((mismatch["status"],mismatch["source_replay_match"]),("UNKNOWN",False))

if __name__=="__main__":
    unittest.main()
