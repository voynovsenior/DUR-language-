import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sentinel_typed_slots as s

VM=os.getenv("GENESIS_SENTINEL_DUR")
def wire(rows):
    return ("DURIR 8 i64-bool-checked\n"+rows+"\n").encode()
KNOWN=wire("""fn leaf 0 1 i64 a:i64 b:i64
arg 0
arg 1
add
bind 0
local 0
ret
end
fn main 2 3 i64
const 10
const 20
call 0
const 1
const 2
call 0
add
ret
end""")
class Boundary(unittest.TestCase):
    def test_exact_hand_derived_bound(self):
        self.assertEqual(s.calculate(KNOWN,"main"),{"max_fuel":20,"max_path_fuel":20,"max_call_depth":2,
                         "max_frame_stack":3,"max_frame_locals":1,"max_live_scalar_slots":5})
        self.assertEqual(s.calculate(KNOWN,"leaf")["max_live_scalar_slots"],4)
    def test_malformed_and_unsupported_fail_closed(self):
        for bad in (KNOWN.replace(b"local 0",b"local 1"),KNOWN.replace(b"bind 0",b"bind 1"),
                    KNOWN.replace(b"arg 0",b"arg 9"),KNOWN.replace(b"add\nbind",b"eq\nbind"),
                    KNOWN.replace(b"const 10",b"const 01"),KNOWN.replace(b"call 0",b"call 1"),
                    KNOWN.replace(b"local 0",b"call 0"),KNOWN.replace(b"arg 1",b"bool true"),
                    KNOWN.replace(b"ret\nend",b"ret\nconst 0\nend"),KNOWN.replace(b"call 0",b"call 9"),
                    KNOWN[:-1],KNOWN+b"\n"):
            self.assertNotEqual(bad,KNOWN);self.assertEqual(s.inspect(bad)["status"],"UNSUPPORTED")
        b=wire("""fn main 0 1 i64
bool true
brfalse 4
const 1
ret
const 7
ret
end""")
        self.assertEqual(s.calculate(b,"main")["max_fuel"],6);self.assertEqual(s.calculate(b,"main")["max_path_fuel"],4)
        for bad in (b.replace(b"brfalse 4",b"brfalse 0"),b.replace(b"brfalse 4",b"brfalse 3"),
                    b.replace(b"brfalse 4",b"brfalse 99"),b.replace(b"bool true",b"const 1"),
                    b.replace(b"const 7\nret",b"local 0\nret")):
            self.assertEqual(s.inspect(bad)["status"],"UNSUPPORTED")

PROGRAMS=[
("main","int leaf(int a,int b){int v=a+b;return v;} int main(){return leaf(10,20)+leaf(1,2);}",[()]),
("f","int leaf(int a,int b){int v=a+b;return v;} int f(int x,int y,bool enabled){int saved=leaf(x,y); if(enabled){return saved+leaf(x,y);}else{return leaf(y,1);}} int main(){return 0;}",
 tuple(itertools.product([-1,0,1,100,9223372036854775807],[-1,0,1],[False,True]))),
("f","int f(int x,int y,bool enabled){if(enabled){return x/y;}else{return x<<y;}} int main(){return 0;}",
 tuple(itertools.product([-9223372036854775808,-1,0,1,9223372036854775807],[-1,0,1,64],[False,True]))),
("f","bool test(bool a,bool b){return a&&b;} bool f(int x,int y,bool a){return a && test(x<y,y/x>0);} int main(){return 0;}",
 tuple(itertools.product([-1,0,1],[0,1],[False,True]))),
("f","int unused(int a){int p=a+1;int q=p*3;return q+1;} int f(int x){int a=x+1;return a;} int main(){return 0;}",[(0,),(-1,),(9223372036854775807,)]),
("f","int leaf(int a){return a+1;} int other(int a){return leaf(a)+leaf(a);} int f(int x){return 1+other(x);} int main(){return 0;}",[(0,),(-1,),(9223372036854775807,)])
]
@unittest.skipUnless(VM,"actual compiler and VM required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self): self.temp.cleanup()
    def lower(self,text):
        p=self.root/"source.dur";p.write_text(text+"\n")
        return subprocess.check_output([VM,"typed","ir",p])
    def inspect(self,ir,fn,**kw):
        opts=dict(compiler=Path(VM),compiler_sha256=self.pin);opts.update(kw)
        return s.inspect(ir,fn,**opts)
    def test_actual_static_and_runtime_bounds(self):
        count=traps=0
        for fn,source,vectors in PROGRAMS:
            ir=self.lower(source)
            report=self.inspect(ir,fn);self.assertEqual(report["status"],"VERIFIED",report)
            model=report["independent_model"];p=self.root/"source.durir";p.write_bytes(ir)
            self.assertFalse(report["certified"])
            for values in vectors:
                args=["--function",fn,"--fuel",str(model["max_fuel"]),"--slot-budget",str(model["max_live_scalar_slots"]),"--trace","0"]
                for value in values: args+=["--arg",str(value).lower()]
                v=json.loads(subprocess.check_output([VM,"typed","run",p,*args]))
                self.assertEqual(v["static_live_scalar_slots"],model["max_live_scalar_slots"])
                self.assertLessEqual(v["peak_live_scalar_slots"],model["max_live_scalar_slots"])
                self.assertLessEqual(v["fuel_used"],model["max_path_fuel"])
                if v["outcome"]=="trapped":traps+=1
                else:self.assertEqual(v["outcome"],"returned")
                count+=1
            r=self.inspect(ir,fn,budget=model["max_fuel"],slot_budget=model["max_live_scalar_slots"])
            self.assertEqual(r["status"],"VERIFIED",r)
            if model["max_fuel"]>1:
                r=self.inspect(ir,fn,budget=model["max_fuel"]-1)
                self.assertEqual(r["status"],"FAILED",r)
            if model["max_live_scalar_slots"]>1:
                r=self.inspect(ir,fn,slot_budget=model["max_live_scalar_slots"]-1)
                self.assertEqual(r["status"],"FAILED",r)
        self.assertEqual(count,89);self.assertGreater(traps,0)
    def test_receipt_mutants_and_pin_mismatch(self):
        ir=self.lower(PROGRAMS[0][1]);r=self.inspect(ir,"main");self.assertEqual(r["status"],"VERIFIED")
        for key,bad in (("max_live_scalar_slots",0),("max_fuel",1),("max_call_depth",1),("max_frame_stack",0),
                        ("max_frame_locals",True),("effects",["network"]),("slot_budget",10),("scope","certified")):
            with patch.object(s.bounded,"bounded_run",return_value=(0,json.dumps(dict(r["receipt"],**{key:bad})).encode())):
                self.assertEqual(self.inspect(ir,"main")["status"],"UNKNOWN")
        raw=json.dumps(r["receipt"])[:-1]+',"max_fuel":'+str(r["receipt"]["max_fuel"])+"}"
        with patch.object(s.bounded,"bounded_run",return_value=(0,raw.encode())):
            self.assertEqual(self.inspect(ir,"main")["status"],"UNKNOWN")
        with patch.object(s.bounded,"bounded_run",side_effect=AssertionError("must not execute")):
            result=self.inspect(ir,"main",compiler_sha256="0"*64)
            self.assertEqual(result["status"],"UNKNOWN")
