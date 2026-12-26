"""L4 equivalence of bounded lexical shadows versus explicit renamed scalar locals."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import sentinel_module_equivalence as m
from test_sentinel_module_equivalence import domain,manifest
import verify_typed_i64_smt as pin

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
SCOPED="""int carry(bool flag,int x){mut int y=x;{int x=x+1;y=x;}if(flag){return y;}else{return x;}}
int guard(bool flag,int x){{int x=1/x;}if(flag){return x;}else{return 42;}}
int main(){return carry(true,41);}
"""
REFERENCE="""int carry(bool flag,int x){int inner=x+1;if(!flag){return x;}else{return inner;}}
int guard(bool flag,int x){int checked=1/x;if(!flag){return 42;}else{return x;}}
int main(){return carry(true,41);}
"""
@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class NativeLexicalShadowEquivalence(unittest.TestCase):
    def test_selected_scopes_and_alpha_renamed_scalar_reference(self):
        sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            a,b=(Path(td)/name for name in ("scoped.dur","reference.dur"))
            a.write_text(SCOPED);b.write_text(REFERENCE)
            irs=[]
            for source in (a,b):
                ir=source.with_suffix(".durir")
                ir.write_bytes(subprocess.check_output([VM,"typed","ir",source]))
                irs.append(ir)
            self.assertNotEqual(irs[0].read_bytes(),irs[1].read_bytes())
            for flag in (False,True):
                fs={"carry":domain([{"equals":flag},None]),
                    "guard":domain([{"equals":flag},None]),"main":domain([])}
                report=m.inspect(a,b,manifest(fs),compiler=VM,compiler_sha256=sha,z3_library=Z3,timeout=5000)
                self.assertEqual(report["status"],"VERIFIED",report)
                self.assertFalse(report["certified"])
                self.assertEqual(report["coverage"]["VERIFIED"],3,report)
                self.assertEqual(set(report["inventory"]),{"carry","guard","main"})
                print(json.dumps({"domain_flag":flag,"report":report},sort_keys=True),flush=True)
            observed=0
            values=(pin.MIN,pin.MIN+1,-1,0,1,41,pin.MAX-1,pin.MAX)
            for ir,n,flag,x in itertools.product(irs,("carry","guard"),(False,True),values):
                result=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,
                    "--arg",str(flag).lower(),"--arg",str(x)]))
                trap="overflow" if n=="carry" and x==pin.MAX else "division_by_zero" if n=="guard" and x==0 else None
                if trap:
                    self.assertEqual((result["outcome"],result["trap"]["kind"]),("trapped",trap))
                else:
                    value=(x+1 if flag else x) if n=="carry" else (x if flag else 42)
                    self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(value)}))
                observed+=1
            self.assertEqual(observed,64)
            print(f"lexical_shadow_reference_vm_observations={observed}",flush=True)

if __name__=="__main__":
    unittest.main()
