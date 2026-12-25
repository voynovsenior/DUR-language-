"""Checked immutable root binding proof, including unused first traps."""
import hashlib
import itertools
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
import conditional_scalar_calls as calls
import sentinel
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin
import verify_typed_scalar_tree_smt as tree
from test_conditional_scalar_calls import wire
from test_sentinel_typed_precondition import spec,bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
class Boundary(unittest.TestCase):
    def test_bad_slots_branch_writes_and_order(self):
        def w(ops):return wire({"f":(["i64","bool"],"i64",ops)})
        good=w(["arg 0","bind 0","arg 1","brfalse 6","local 0","ret","const 0","ret"])
        self.assertEqual(calls.parse(good,"f")[2]["bindings"],1)
        for ops in (["local 0","bind 0","const 1","ret"],
                    ["arg 0","bind 1","const 1","ret"],
                    ["arg 0","arg 0","bind 0","const 1","ret"],
                    ["arg 0","bind 0","arg 1","bind 0","const 1","ret"],
                    ["arg 0","bind 8","const 1","ret"],
                    ["arg 0","bind 0","local 1","ret"],
                    ["arg 1","bind 0","local 0","const 1","add","ret"],
                    ["arg 1","brfalse 6","arg 0","bind 0","local 0","ret","const 0","ret"],
                    ["arg 0","bind 0","arg 0","store 0","local 0","ret"]):
            with self.subTest(ops=ops),self.assertRaises(sentinel.Unknown):calls.parse(w(ops),"f")

@unittest.skipUnless(VM and Z3,"actual pinned solver and VM required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.blob=Path(VM).read_bytes();self.sha=hashlib.sha256(self.blob).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def src(self,n,body):
        p=self.root/(n+".dur");p.write_text(body+"\nint main(){return 0;}\n");return p
    def report(self,mode,a,b,raw,status):
        r=s.inspect(mode,a,b,raw,compiler=VM,compiler_sha256=self.sha,function="f",z3_library=Z3,timeout=5000)
        self.assertEqual(r["status"],status,r);self.assertFalse(r["certified"])
        if status in ("VERIFIED","FAILED"):
            self.assertIn("local_bindings",r);self.assertEqual(r["precondition_status"],"sat")
        return r
    def test_checked_locals_and_postcondition(self):
        a=self.src("a","int f(int x,int y){int t=x+y;int u=t-y;return u;}")
        b=self.src("b","int f(int x,int y){return x;}")
        pre=[bounds(-100,100),bounds(-100,100)]
        r=self.report("equiv",a,b,spec(pre),"VERIFIED");self.assertEqual(r["local_bindings"],{"before":2,"after":0})
        self.report("contract",a,None,spec(pre,bounds(-100,100)),"VERIFIED")
        r=self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX),bounds(1,1)]),"FAILED")
        self.assertEqual(r["violation"],{"before":["trapped","overflow"],"after":["returned",str(pin.MAX)]})
    def test_unused_local_trap_precedes_later_initializer_and_return_branch(self):
        a=self.src("a","int f(int x,bool enabled){int ignored=x+1;int alsoIgnored=x/0;if(enabled){return x;}else{return 0;}}")
        b=self.src("b","int f(int x,bool enabled){return x/0;}")
        r=self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX),None]),"FAILED")
        self.assertEqual(r["violation"],{"before":["trapped","overflow"],"after":["trapped","division_by_zero"]})
        self.report("equiv",a,b,spec([bounds(0,0),None]),"VERIFIED")
        a=self.src("c","int f(int x,bool enabled){int ignored=x+1;if(enabled){return x;}else{return x/0;}}")
        b=self.src("d","int f(int x,bool enabled){return x;}")
        self.report("equiv",a,b,spec([bounds(0,0),{"equals":True}]),"VERIFIED")
        r=self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX),{"equals":True}]),"FAILED")
        self.assertEqual(r["violation"]["before"],["trapped","overflow"])
    def test_calls_binding_and_independent_vm_matrix(self):
        a=self.src("a","int inc(int x){int t=x+1;return t;} int f(int x,bool enabled){int t=inc(x);bool valid=t>0;if(enabled){return t;}else{if(valid){return t-t;}else{return t/0;}}}")
        b=self.src("b","int f(int x,bool enabled){if(enabled){return x+1;}else{if(x+1>0){return 0;}else{return x/0;}}}")
        self.report("equiv",a,b,spec([bounds(-100,100),None]),"VERIFIED")
        ir=subprocess.check_output([VM,"typed","ir",a]);program=calls.parse(ir,"f")[2]
        for x,e in itertools.product((pin.MIN,-1,0,1,pin.MAX),(False,True)):
            expected=("trapped","overflow") if x==pin.MAX else ("returned",x+1) if e else ("returned",0) if x+1>0 else ("trapped","division_by_zero")
            self.assertEqual(calls.concrete(program,[x,e]),expected)
            self.assertEqual(tree.vm_outcome(self.blob,ir,"f",[x,e],"i64"),expected)

if __name__=="__main__":unittest.main()
