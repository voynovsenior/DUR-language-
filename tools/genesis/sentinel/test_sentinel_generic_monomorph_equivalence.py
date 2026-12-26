"""L4 equivalence of one explicit scalar generic specialization to a concrete body."""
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
GENERIC="""T choose<T>(bool flag,T a,T b){T x=a;if(flag){return x;}else{return b;}}
int calc(bool flag,int a,int b){int x=choose::<int>(flag,a,b);return x+1;}
int main(){return calc(true,41,0);}
"""
CONCRETE="""int choose(bool flag,int a,int b){if(!flag){return b;}else{return a;}}
int calc(bool flag,int a,int b){int x=choose(flag,a,b);return x+1;}
int main(){return calc(true,41,0);}
"""

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class NativeGenericEquivalence(unittest.TestCase):
    def test_selected_generic_instantiation_and_concrete_body(self):
        sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            a,b=(Path(td)/name for name in ("generic.dur","concrete.dur"))
            a.write_text(GENERIC);b.write_text(CONCRETE)
            irs=[]
            for source in (a,b):
                ir=source.with_suffix(".durir")
                ir.write_bytes(subprocess.check_output([VM,"typed","ir",source]))
                irs.append(ir)
            self.assertNotEqual(irs[0].read_bytes(),irs[1].read_bytes())
            for flag in (False,True):
                fs={"choose":domain([{"equals":flag},None,None]),
                    "calc":domain([{"equals":flag},None,None]),"main":domain([])}
                report=m.inspect(a,b,manifest(fs),compiler=VM,compiler_sha256=sha,z3_library=Z3,timeout=5000)
                self.assertEqual(report["status"],"VERIFIED",report)
                self.assertFalse(report["certified"])
                self.assertEqual(report["coverage"]["VERIFIED"],3,report)
                self.assertEqual(set(report["inventory"]),{"calc","choose","main"})
                print(json.dumps({"domain_flag":flag,"report":report},sort_keys=True),flush=True)
            observed=0
            values=(pin.MIN,-1,0,pin.MAX)
            for ir,n,flag,a_value,b_value in itertools.product(irs,("choose","calc"),(False,True),values,values):
                result=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,
                    "--arg",str(flag).lower(),"--arg",str(a_value),"--arg",str(b_value)]))
                value=a_value if flag else b_value
                if n=="calc" and value==pin.MAX:
                    self.assertEqual((result["outcome"],result["trap"]["kind"]),("trapped","overflow"))
                else:
                    self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(value+(n=="calc"))}))
                observed+=1
            self.assertEqual(observed,128)
            print(f"generic_concrete_vm_observations={observed}",flush=True)

if __name__=="__main__":
    unittest.main()
