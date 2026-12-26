"""L4 equivalence on one own bounded C++ scalar import, not C++ semantics."""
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
CPP="""#include <cstdint>
namespace dur_source {
std::int64_t choose(bool flag,std::int64_t a,std::int64_t b){
 if(flag){return (a & b) ^ (a | b);}else{return a & b;}
}
std::int64_t calc(bool flag,std::int64_t a,std::int64_t b){
 const std::int64_t x=choose(flag,a,b);return x ^ (std::int64_t{1}+std::int64_t{2});
}
std::int64_t main(){return calc(true,std::int64_t{41},std::int64_t{0});}
}
"""
DUR="""int choose(bool flag,int a,int b){if(!flag){return a&b;}else{return a^b;}}
int calc(bool flag,int a,int b){int x=choose(flag,a,b);return x^3;}
int main(){return calc(true,41,0);}
"""
@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class NativeCppImportEquivalence(unittest.TestCase):
    def test_selected_imported_scalar_module_and_explicit_reference(self):
        sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);cpp=p/"fixture.cpp";a=p/"imported.dur";b=p/"reference.dur"
            cpp.write_text(CPP); b.write_text(DUR)
            a.write_bytes(subprocess.check_output([VM,"typed","import-source",cpp,"--from","cpp"]))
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
                value=(a_value^b_value) if flag else (a_value&b_value)
                if n=="calc":value^=3
                self.assertEqual((result["outcome"],result["value"]),("returned",{"int":str(value)}))
                observed+=1
            self.assertEqual(observed,128)
            print(f"cpp_import_reference_vm_observations={observed}",flush=True)

if __name__=="__main__":
    unittest.main()
