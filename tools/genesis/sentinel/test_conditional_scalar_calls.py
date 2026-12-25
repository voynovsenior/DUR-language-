"""Actual pinned conditional call-tree proofs and fail-closed mutations."""
import hashlib
import itertools
import os
from pathlib import Path
import tempfile
import unittest

import conditional_scalar_calls as calls
import sentinel
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin
import verify_typed_scalar_tree_smt as tree
from test_sentinel_typed_precondition import spec,bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")

def wire(functions):
    fs=dict(functions,main=([],"i64",["const 0","ret"]))
    lines=["DURIR 8 i64-bool-checked"]
    for name,(ts,r,ops) in sorted(fs.items()):
        lines.append(f"fn {name} 0 1 {r}"+''.join(f" p{i}:{t}" for i,t in enumerate(ts)))
        lines.extend(ops+["end"])
    return ("\n".join(lines)+"\n").encode()

class Boundaries(unittest.TestCase):
    def test_strict_call_graph(self):
        f={"a":(["i64"],"i64",["arg 0","ret"]),"f":(["i64"],"i64",["arg 0","call 0","ret"])}
        good=wire(f)
        self.assertEqual(calls.parse(good,"f")[2]["expanded"],5)
        for bad in (good.replace(b"call 0",b"call 1"),good.replace(b"call 0",b"call 2"),
                    good.replace(b"call 0",b"call 99"),good.replace(b"call 0",b"call 00"),
                    good.replace(b"arg 0\ncall 0",b"call 0"),good.replace(b"call 0\n",b""),
                    good.replace(b"fn a 0 1 i64 p0:i64",b"fn a 0 1 i64 p0:bool"),
                    wire(dict(f,a=(["i64"],"i64",["arg 0","call 1","ret"])))):
            with self.subTest(bad=bad),self.assertRaises(sentinel.Unknown):calls.parse(bad,"f")
        bad=wire(dict(f,f=(["i64"],"i64",["bool true","brfalse 5","arg 0","call 0","ret","call 99","ret"])))
        with self.assertRaises(sentinel.Unknown):calls.parse(bad,"f")
    def test_expansion_and_depth(self):
        fs={"a0":([],"i64",["const 1","ret"])}
        for i in range(1,7):fs[f"a{i}"]=([],"i64",[f"call {i-1}",f"call {i-1}","add","ret"])
        fs["f"]=(["i64"],"i64",["call 6","ret"])
        self.assertEqual(calls.concrete(calls.parse(wire(fs),"f")[2],[0]),("returned",64))
        fs["f"]=(["i64"],"i64",["call 6"]*4+["add"]*3+["ret"])
        with self.assertRaises(sentinel.Unknown):calls.parse(wire(fs),"f")
        fs["a7"]=([],"i64",["call 6","ret"])
        fs["f"]=(["i64"],"i64",["call 7","ret"])
        with self.assertRaises(sentinel.Unknown):calls.parse(wire(fs),"f")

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
            self.assertIn("call_expansion",r)
            self.assertEqual(r["precondition_status"],"sat")
        return r
    def test_checked_nested_calls_equivalence_contract(self):
        a=self.src("a","int addone(int x){return x+1;} int twice(int x){return addone(addone(x));} int f(int x){return twice(x);}")
        b=self.src("b","int f(int x){return x+2;}")
        self.report("equiv",a,b,spec([bounds(-100,100)]),"VERIFIED")
        self.report("contract",a,None,spec([bounds(-100,100)],bounds(-98,102)),"VERIFIED")
        r=self.report("contract",a,None,spec([bounds(pin.MAX-1,pin.MAX-1)],bounds(pin.MIN,pin.MAX)),"FAILED")
        self.assertEqual(r["violation"]["before"],["trapped","overflow"])
    def test_selected_branch_and_eager_unused_argument(self):
        a=self.src("a","int choose(bool enabled,int x){if(enabled){return x;}else{return x/0;}} int f(int x,bool enabled){return choose(enabled,x);}")
        b=self.src("b","int f(int x,bool enabled){return x;}")
        self.report("equiv",a,b,spec([None,{"equals":True}]),"VERIFIED")
        r=self.report("equiv",a,b,spec([None,{"equals":False}]),"FAILED")
        self.assertEqual(r["violation"]["before"],["trapped","division_by_zero"])
        a=self.src("eager","int ignore(int a,int b){return 0;} int f(int x){return ignore(x+1,x/0);}")
        b=self.src("slow","int f(int x){return x/0;}")
        r=self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX)]),"FAILED")
        self.assertEqual(r["violation"],{"before":["trapped","overflow"],"after":["trapped","division_by_zero"]})
        self.report("equiv",a,b,spec([bounds(0,0)]),"VERIFIED")
        a=self.src("swapped","int ignore(int a,int b){return 0;} int f(int x){return ignore(x/0,x+1);}")
        self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX)]),"VERIFIED")
    def test_argument_order_bool_and_nullary(self):
        a=self.src("a","int zero(){return 0;} bool helper(int x,int y){return x<y;} bool f(int x,int y){return helper(x, y+zero());}")
        b=self.src("b","bool f(int x,int y){return x<y;}")
        self.report("equiv",a,b,spec([bounds(-5,5),None]),"VERIFIED")
        b=self.src("mutant","bool f(int x,int y){return y<x;}")
        self.report("equiv",a,b,spec([bounds(-5,5),None]),"FAILED")
    def test_original_vm_matrix(self):
        a=self.src("a","int helper(int x,bool flip){if(flip){return x+1;}else{return x/0;}} int f(int x,bool flip){return helper(x,flip);}")
        import subprocess
        ir=subprocess.check_output([VM,"typed","ir",a]);program=calls.parse(ir,"f")[2]
        for x,flip in itertools.product((pin.MIN,-1,0,1,pin.MAX), (False,True)):
            outcome=("trapped","division_by_zero") if not flip else ("trapped","overflow") if x==pin.MAX else ("returned",x+1)
            self.assertEqual(calls.concrete(program,[x,flip]),outcome)
            self.assertEqual(tree.vm_outcome(self.blob,ir,"f",[x,flip],"i64"),outcome)

if __name__=="__main__":unittest.main()
