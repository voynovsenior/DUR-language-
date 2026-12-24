import os
import unittest
from pathlib import Path
import subprocess
import tempfile
import json
from itertools import product
import verify_typed_total_local_linear_smt as s

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def lower(ret,body):
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"f.dur";p.write_text(ret+" f(int x,int y,bool enabled) { "+body+" }\nint main() { return 0; }\n")
        return subprocess.check_output([VM,"typed","ir",str(p)])

@unittest.skipUnless(VM and Z3,"requires real VM & pinned Z3")
class Native(unittest.TestCase):
    def pair(self,ret,a,b,status):
        l,r=lower(ret,a),lower(ret,b)
        report=s.compare(l,r,"f",dur=VM,library=Z3,timeout=5000)
        self.assertEqual(report["status"],status,report)
        return report
    def test_equivalent(self):
        for t,a,b in [
            ("int","int v=x^y; return v+1;","return (y^x)+1;"),
            ("int","int x1=x&y; int y1=x1|y; return y1;","return y;"),
            ("bool","bool b=x<y; return b==enabled;","return !(x>=y)==enabled;"),
            ("bool","return x<y;","bool b=y>x; return b;"),
            ("bool","int u=~x; return u!=y;","return (~x)!=y;"),
            ("int","int u=y;return (x/u)+(x<<u);","return (x/y)+(x<<y);")
        ]:
            with self.subTest(a=a): self.pair(t,a,b,"SOLVER_UNSAT_EQUIVALENT")
    def test_mutations(self):
        for t,a,b in [
            ("bool","bool b=x<y;return b==enabled;","return (x<=y)==enabled;"),
            ("int","int v=x&y;return v;","return x|y;"),
            ("int","int v=y;return (x/0)+(x<<64);","return (x<<64)+(x/0);"),
            ("int","int u=x;return u+1;","return x;"),
        ]:
            with self.subTest(a=a):
                report=self.pair(t,a,b,"CHECKED_COUNTEREXAMPLE")
                self.assertNotEqual(report["before"],report["after"])
    def test_guard_vm(self):
        for ret,body in [("int","int u=y;return (x/u)+(x<<u);"),("bool","bool b=x<y;return b==enabled;")]:
            original=lower(ret,body); _,ty,_=s.linear(original,"f");g=s.guarded(original,"f",ty)
            with tempfile.TemporaryDirectory() as d:
                paths=[Path(d)/"o.durir",Path(d)/"g.durir"]; paths[0].write_bytes(original);paths[1].write_bytes(g)
                for x,y,b in product([-(1<<63),-1,0,1,(1<<63)-1],[-1,0,1,63,64],[False,True]):
                    args=["--function","f","--arg",str(x),"--arg",str(y),"--arg",str(b).lower(),"--trace","0"]
                    outcomes=[]
                    for path in paths:
                        v=json.loads(subprocess.check_output([VM,"typed","run",str(path),*args]))
                        outcomes.append((v["outcome"],v["value"] if v["outcome"]=="returned" else v["trap"]["kind"]))
                    self.assertEqual(*outcomes)
    def test_refusals(self):
        self.pair("int","int v=x/y;return 0;","return 0;","UNKNOWN")
        self.pair("int","int v=x;if(enabled){return v;}else{return 0;}","return x;","UNKNOWN")
        self.pair("int","return x;","return x;","UNKNOWN")
        l=lower("bool","bool tmp=enabled;return tmp;"); r=lower("bool","return !enabled;")
        for bad in (l.replace(b"bind 0",b"bind 1"), l.replace(b"local 0",b"local 7")):
            self.assertEqual(s.compare(bad,r,"f",library=Z3,dur=VM)["status"],"UNKNOWN")
        self.assertEqual(s.compare(l,r,"f",library=Z3)["status"],"UNKNOWN")
