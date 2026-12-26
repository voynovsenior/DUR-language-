"""L4 equivalence of a bounded, scalar static-trait call versus explicit arithmetic."""
import hashlib
import json
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
import sentinel_module_equivalence as m
from test_sentinel_module_equivalence import domain,manifest
from test_sentinel_typed_precondition import bounds
import verify_typed_i64_smt as pin

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
PREFIX="""trait Math{pure static int calc(Self x,int y);}
trait Flag{pure static int calc(Self x,int y);}
impl Math for int{static int calc(int x,int y){return x+y;}}
"""
A=PREFIX+"""impl Flag for bool{static int calc(bool x,int y){
if(x){return Math::int::calc(y,1);}else{return Math::int::calc(y,0);}}}
int main(){return Flag::bool::calc(true,41);}
"""
B=PREFIX+"""impl Flag for bool{static int calc(bool x,int y){
if(x){return Math::int::calc(1,y);}else{return y;}}}
int main(){return Flag::bool::calc(true,41);}
"""

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class NativeStaticTrait(unittest.TestCase):
    def test_static_dispatch_and_inline_arithmetic_same_selected_module(self):
        sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            a,b=(Path(td)/name for name in ("dispatch.dur","arithmetic.dur"))
            a.write_text(A)
            b.write_text(B)
            coverage=[]
            irs=[]
            for source in (a,b):
                ir=source.with_suffix(".durir")
                ir.write_bytes(subprocess.check_output([VM,"typed","ir",source]))
                irs.append(ir)
            self.assertNotEqual(irs[0].read_bytes(),irs[1].read_bytes())
            for flag,lo,hi in ((False,pin.MIN,-1),(True,0,pin.MAX)):
                fs={
                    "__genesis_trait_Math_i64_calc":domain([bounds(lo,hi),None]),
                    "__genesis_trait_Flag_bool_calc":domain([{"equals":flag},None]),
                    "main":domain([]),
                }
                report=m.inspect(a,b,manifest(fs),compiler=VM,compiler_sha256=sha,z3_library=Z3,timeout=5000)
                self.assertEqual(report["status"],"VERIFIED",report)
                self.assertFalse(report["certified"])
                self.assertEqual(report["coverage"]["VERIFIED"],3,report)
                coverage.append(report)
                print(json.dumps({"domain_flag":flag,"math_lower":str(lo),"math_upper":str(hi),
                                  "coverage":report["coverage"],"functions":report["functions"]},
                                 sort_keys=True),flush=True)
            self.assertEqual(len(coverage),2)
            observed=0
            for ir in irs:
                for flag in (False,True):
                    for y in (pin.MIN,-1,0,1,41,pin.MAX-1,pin.MAX):
                        result=json.loads(subprocess.check_output([VM,"typed","run",ir,
                            "--function","__genesis_trait_Flag_bool_calc","--arg",
                            str(flag).lower(),"--arg",str(y)]))
                        if flag and y==pin.MAX:
                            self.assertEqual((result["outcome"],result["trap"]["kind"]),("trapped","overflow"))
                        else:
                            self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(y+int(flag))}))
                        observed+=1
            print(f"original_vm_observations={observed}",flush=True)

if __name__=="__main__":
    unittest.main()
