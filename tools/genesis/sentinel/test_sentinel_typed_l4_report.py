import os
import hashlib
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
import sentinel_typed_l4_report as s

VM=os.getenv("GENESIS_SENTINEL_DUR");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
SIG="int f(int x,int y,bool enabled)"
CASES=[
    ("terminal-tree","if(enabled){return x/y;}else{return x;}","if(!enabled){return x;}else{return x/y;}","if(enabled){return y/x;}else{return x;}"),
    ("total-local-tree","int t=x&y;if(enabled){return t;}else{return x/y;}","if(enabled){return y&x;}else{return x/y;}","if(enabled){return x|y;}else{return x/y;}"),
    ("total-local-linear","int t=x&y;return t;","return y&x;","return x|y;"),
]

@unittest.skipUnless(VM and Z3,"actual VM and pinned solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self): self.temp.cleanup()
    def cases(self,i):
        profile,a,b,c=CASES[i]
        files=[]
        for j,body in enumerate((a,b,c)):
            p=self.root/(str(j)+".dur");p.write_text(SIG+"{"+body+"}\nint main(){return 0;}\n");files.append(p)
        return profile,*files
    def report(self,a,b,profile,**extra):
        opts=dict(compiler=Path(VM),compiler_sha256=self.pin,function="f",l4_profile=profile,z3_library=Path(Z3),timeout=5000)
        opts.update(extra)
        return s.inspect_report(a,b,**opts)
    def never_certifies(self,r):
        self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
        for n in ("L2","L3"): self.assertEqual(r["levels"][n]["status"],"UNSUPPORTED")
    def test_actual_unsat_and_sat_for_each_profile(self):
        for i in range(len(CASES)):
            profile,a,b,c=self.cases(i)
            for other,status in ((b,"VERIFIED"),(c,"FAILED")):
                with self.subTest(profile=profile,status=status):
                    r=self.report(a,other,profile);self.never_certifies(r);l4=r["levels"]["L4"]
                    self.assertEqual(l4["status"],status,r)
                    proof=l4["receipt"];self.assertEqual(proof["before_ir_sha256"],r["ir_sha256"])
                    self.assertEqual(proof["after_ir_sha256"],r["after_input"]["ir_sha256"])
                    self.assertEqual(proof["query_sha256"],l4["query_sha256"])
                    if status=="FAILED": self.assertEqual(proof["vm_sha256"],self.pin);self.assertNotEqual(proof["before"],proof["after"])
    def test_source_and_canonical_ir_snapshots(self):
        profile,a,b,_=self.cases(0)
        ir_a=self.root/"a.durir";ir_b=self.root/"b.durir"
        import subprocess
        for src,wire in ((a,ir_a),(b,ir_b)):wire.write_bytes(subprocess.check_output([VM,"typed","ir",src]))
        r=self.report(ir_a,ir_b,profile)
        self.assertEqual(r["levels"]["L4"]["status"],"VERIFIED")
        self.assertEqual(r["ir_sha256"],hashlib.sha256(ir_a.read_bytes()).hexdigest())
        self.assertEqual(r["after_input"]["ir_sha256"],hashlib.sha256(ir_b.read_bytes()).hexdigest())
    def test_pin_mismatch_never_runs_compiler_or_loads_solver(self):
        profile,a,b,_=self.cases(0)
        with patch.object(s.base,"inspect_report",side_effect=AssertionError("compiler must not execute")):
            r=self.report(a,b,profile,compiler_sha256="0"*64)
            self.assertEqual(r["levels"]["L4"]["status"],"UNKNOWN")
        bad=self.root/"bad.so";bad.write_bytes(b"not z3")
        with patch.object(s.tree,"compare",side_effect=AssertionError("solver must not load")):
            r=self.report(a,b,profile,z3_library=bad)
            self.assertEqual(r["levels"]["L4"]["status"],"UNKNOWN");self.assertIn("pin mismatch",r["levels"]["L4"]["reason"])
    def test_unsupported_unknown_and_after_rejection(self):
        profile,a,b,_=self.cases(0)
        self.assertEqual(self.report(a,b,"future")["levels"]["L4"]["status"],"UNSUPPORTED")
        self.assertEqual(self.report(a,b,"total-local-linear")["levels"]["L4"]["status"],"UNSUPPORTED")
        self.assertEqual(self.report(a,b,profile,z3_library=None)["levels"]["L4"]["status"],"UNKNOWN")
        self.assertEqual(self.report(a,b,profile,timeout=0)["levels"]["L4"]["status"],"UNKNOWN")
        bad=self.root/"bad.dur";bad.write_text("int main(){return true;}")
        r=self.report(a,bad,profile);self.assertEqual(r["after_input"]["admission"]["status"],"FAILED")
        self.assertEqual(r["levels"]["L4"]["status"],"FAILED");self.assertNotIn("receipt",r["levels"]["L4"])
        with patch.object(s.tree,"compare",return_value={"status":"UNKNOWN","reason":"solver timeout"}):
            self.assertEqual(self.report(a,b,profile)["levels"]["L4"]["status"],"UNKNOWN")
    def test_forged_receipt_and_forged_counterexample(self):
        profile,a,b,c=self.cases(0)
        good=self.report(a,b,profile)["levels"]["L4"]["receipt"]
        for key,bad in (("query_sha256","0"*64),("after_ir_sha256","0"*64),("before_ir_sha256","0"*64),("function","other"),("z3_version","0")):
            with patch.object(s.tree,"compare",return_value=dict(good,**{key:bad})):
                self.assertEqual(self.report(a,b,profile)["levels"]["L4"]["status"],"UNKNOWN")
        bad=self.report(a,c,profile)["levels"]["L4"]["receipt"]
        with patch.object(s.tree,"compare",return_value=dict(bad,before=["returned",9999])):
            self.assertEqual(self.report(a,c,profile)["levels"]["L4"]["status"],"UNKNOWN")
    def test_shield_budget_does_not_claim_l4_fuel_equivalence(self):
        profile,a,b,_=self.cases(0);r=self.report(a,b,profile,budget=1)
        self.assertEqual(r["shield"]["status"],"FAILED");self.assertEqual(r["levels"]["L4"]["status"],"VERIFIED")
        self.assertIn("fuel",r["levels"]["L4"]["scope"])

    @unittest.skipUnless(os.getenv("GENESIS_SENTINEL_LLC"),"actual LLVM required")
    def test_combined_actual_l4_l5_and_negative_object(self):
        a,b=self.root/"a.dur",self.root/"b.dur"
        a.write_text("bool f(int x,int y){return x<y;}\nint main(){return 0;}\n")
        b.write_text("bool f(int x,int y){if(x<y){return true;}else{return false;}}\nint main(){return 0;}\n")
        ll=self.root/"a.ll";obj=self.root/"a.o"
        ll.write_bytes(subprocess.check_output([VM,"typed","llvm",a,"--target","arm64-macos"]))
        subprocess.run([os.environ["GENESIS_SENTINEL_LLC"],"-O2","-filetype=obj",ll,"-o",obj],check=True)
        r=self.report(a,b,"terminal-tree",machine_profile="arm64-i64-compare",object_path=obj)
        self.never_certifies(r)
        self.assertEqual((r["levels"]["L4"]["status"],r["levels"]["L5"]["status"]),("VERIFIED","VERIFIED"),r)
        m=bytearray(obj.read_bytes());m[r["levels"]["L5"]["receipt"]["object_offset"]]^=1;obj.write_bytes(m)
        r=self.report(a,b,"terminal-tree",machine_profile="arm64-i64-compare",object_path=obj)
        self.assertEqual((r["levels"]["L4"]["status"],r["levels"]["L5"]["status"]),("VERIFIED","FAILED"),r)
