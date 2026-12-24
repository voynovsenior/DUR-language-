import os
from pathlib import Path
import tempfile
import subprocess
import json
from itertools import product
import unittest
import verify_typed_total_local_tree_smt as s

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
SIG="int f(int x,int y,bool enabled)"
S="if (enabled) { return x; } else { return y; }"
def wire(ops):
    return ("DURIR 8 i64-bool-checked\nfn f 0 1 i64 x:i64 y:i64 enabled:bool\n"+"\n".join(ops)+"\nend\nfn main 2 3 i64\nconst 0\nret\nend\n").encode()
def lower(body):
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"f.dur";path.write_text(SIG+" { "+body+" }\nint main() { return 0; }\n")
        return subprocess.check_output([VM,"typed","ir",str(path)])

@unittest.skipUnless(VM and Z3,"explicit VM and Z3 required")
class Native(unittest.TestCase):
    def pair(self,a,b,status):
        l,r=lower(a),lower(b)
        report=s.compare(l,r,"f",dur=VM,library=Z3,timeout=5000)
        self.assertEqual(report["status"],status,report)
        return report
    def test_equivalent(self):
        for a,b in [
            ("int t=x^y; if(enabled){return t;}else{return x;}","if(enabled){return y^x;}else{return x;}"),
            ("bool b=x<y; if(b){return x;}else{return y;}","if(x>=y){return y;}else{return x;}"),
            ("int t=x&y; int u=t|y; if(enabled){return u;}else{return t;}","if(enabled){return y;}else{return y&x;}"),
            ("int t=~x; bool b=!enabled; if(b){return t;}else{return 1/y;}","if(enabled){return 1/y;}else{return ~x;}"),
            ("bool b=x==y; int unused=x&x; if(b!=enabled){return x;}else{return y;}","if((x!=y)==enabled){return x;}else{return y;}")
        ]:
            with self.subTest(a=a): self.pair(a,b,"SOLVER_UNSAT_EQUIVALENT")
    def test_original_counterexamples(self):
        for a,b in [
            ("int t=x&y; if(enabled){return t;}else{return y;}","if(enabled){return x|y;}else{return y;}"),
            ("bool b=x==0; if(b){return 0;}else{return y/x;}","if(x==0){return y/x;}else{return 0;}"),
            ("int t=x; if(enabled){return t<<64;}else{return 1/0;}","if(enabled){return 1/0;}else{return x<<64;}"),
            ("bool b=!enabled; if(b){return x;}else{return y;}","if(enabled){return x;}else{return y;}")
        ]:
            with self.subTest(a=a):
                r=self.pair(a,b,"CHECKED_COUNTEREXAMPLE")
                self.assertNotEqual(r["before"],r["after"])
                self.assertIn("vm_sha256",r)
    def test_trapping_unused_bindings_never_elided(self):
        for e in ("x+1","1/x","x<<y","-x","x*y"):
            with self.subTest(e=e): self.pair("int unused="+e+";"+S,S,"UNKNOWN")
    def test_original_and_normalized_vm_grid(self):
        # Compare actual VM -> actual VM; no Sentinel interpreter or Z3 for this gate.
        bodies=[
            "int t=x^y; bool flag=t<0; if(enabled){if(flag){return t/y;}else{return t+1;}}else{return x;}",
            "bool flag=x==y; int t=~y; if(flag){return t<<x;}else{return t/y;}",
            "int t=x|y; int u=t&x; if(enabled){return u;}else{return t-x;}",
        ]
        grid=tuple(product([-(1<<63),-1,0,1,(1<<63)-1],[-1,0,1,63,64],[False,True]))
        with tempfile.TemporaryDirectory() as d:
            for body in bodies:
                source=lower(body); normalized,_=s.expand(source,"f"); files=[]
                for name,ir in (("original",source),("expanded",normalized)):
                    path=Path(d)/(name+".durir"); path.write_bytes(ir); files.append(path)
                for x,y,b in grid:
                    args=["--function","f","--fuel","65536","--trace","0","--arg",str(x),"--arg",str(y),"--arg",str(b).lower()]
                    outcomes=[]
                    for path in files:
                        v=json.loads(subprocess.check_output([VM,"typed","run",str(path),*args]))
                        outcomes.append((v["outcome"],v["value"] if v["outcome"]=="returned" else v["trap"]["kind"]))
                    self.assertEqual(*outcomes,msg=str((body,x,y,b)))
    def test_missing_vm_witness(self):
        l=lower("int t=x; if(enabled){return t;}else{return y;}")
        r=lower("if(enabled){return y;}else{return x;}")
        self.assertEqual(s.compare(l,r,"f",library=Z3)["status"],"UNKNOWN")

class Bounds(unittest.TestCase):
    def test_bad_types_slots_and_dead_arms(self):
        prefix=["arg 0","bind 0"];tail=["arg 2","brfalse 6","local 0","ret","arg 1","ret"]
        good=wire(prefix+tail)
        for f in [
            ["local 0","bind 0"]+tail,["arg 0","bind 1"]+tail,
            ["arg 0","arg 1","bind 0"]+tail,["arg 2","bitnot","bind 0"]+tail,
            ["arg 0","not","bind 0"]+tail,["arg 0","arg 2","eq","bind 0"]+tail,
            ["arg 0","arg 1","add","bind 0"]+tail,prefix+["arg 2","brfalse 0","local 0","ret","arg 1","ret"],
            prefix+["arg 2","brfalse 6","local 0","ret","local 1","ret"],
            prefix+["arg 2","brfalse 6","local 0","ret","arg 1","bind 1","arg 0","ret"],
        ]:
            with self.subTest(f=f): self.assertEqual(s.compare(good,wire(f),"f")["status"],"UNKNOWN")
    def test_expansion_bounded_and_no_local_only(self):
        ops=["arg 0","bind 0"]
        for i in range(1,8): ops+=["local "+str(i-1),"local "+str(i-1),"bitxor","bind "+str(i)]
        with self.assertRaises(s.tree.sentinel.Unknown): s.expand(wire(ops+["local 7","ret"]),"f")
        leaf=wire(["arg 2","brfalse 4","arg 0","ret","arg 1","ret"])
        self.assertEqual(s.compare(leaf,leaf,"f")["status"],"UNKNOWN")
