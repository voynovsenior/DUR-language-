"""Conditional contract/equivalence proof with real pinned solver and VM."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import sentinel
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin

VM=os.getenv("GENESIS_SENTINEL_DUR");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def bounds(lo,hi):return {"min":str(lo),"max":str(hi)}
def spec(pre,post=...):
    v={"profile":s.SPEC,"preconditions":pre}
    if post is not ...:v["postcondition"]=post
    return json.dumps(v).encode()

class Boundary(unittest.TestCase):
    def test_strict_constraints_and_nonvacuity(self):
        for raw in (b"{}",b"[]",b'{"profile":"dur3-explicit-preconditions-v1","profile":"dur3-explicit-preconditions-v1","preconditions":[null]}',
                    spec([None]),spec([bounds(pin.MIN,pin.MAX)]),spec([bounds(2,1)]),
                    spec([bounds(pin.MIN-1,2)]),spec([bounds(1,pin.MAX+1)]),
                    b'{"profile":"dur3-explicit-preconditions-v1","preconditions":[{"min":0,"max":"1"}]}',
                    spec([{"min":"-0","max":"1"}]),spec([{"min":"01","max":"1"}]),spec([{"equals":True}]),
                    spec([bounds(0,1),None]),spec([bounds(0,1)],bounds(0,1)),
                    b'{"profile":"dur3-explicit-preconditions-v1","preconditions":[NaN]}'):
            with self.subTest(raw=raw),self.assertRaises((sentinel.Unknown,ValueError,TypeError)):
                s.spec_parse(raw,["i64"],"i64","equiv")
        for raw in (spec([bounds(0,1)]),spec([bounds(0,1)],None),spec([bounds(0,1)],{"equals":True}),
                    spec([bounds(0,1)],bounds(2,1))):
            with self.subTest(raw=raw),self.assertRaises((sentinel.Unknown,ValueError,TypeError)):
                s.spec_parse(raw,["i64"],"i64","contract")
        c,p,w,canon=s.spec_parse(spec([bounds(-2,3),{"equals":False},None],bounds(-5,5)),["i64","bool","i64"],"i64","contract")
        self.assertEqual((c,p,w),([(-2,3),False,None],(-5,5),[-2,False,0]))
        self.assertEqual(s.strict_json(canon)["profile"],s.SPEC)
    def test_bad_compiler_pin_never_executes(self):
        with patch.object(s.base,"inspect_report",side_effect=AssertionError("compiler must not execute")):
            r=s.inspect("contract",Path("missing.dur"),None,spec([bounds(0,1)],bounds(0,1)),compiler=None)
        self.assertEqual(r["status"],"UNKNOWN")
        self.assertFalse(r["certified"])

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def source(self,name,body):
        p=self.root/(name+".dur");p.write_text(body+"\nint main(){return 0;}\n");return p
    def report(self,mode,a,b,raw,**extra):
        opts=dict(compiler=Path(VM),compiler_sha256=self.pin,function="f",z3_library=Path(Z3),timeout=5000)
        opts.update(extra)
        r=s.inspect(mode,a,b,raw,**opts);self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
        return r
    def to_ir(self,a):
        p=a.with_suffix(".durir");p.write_bytes(subprocess.check_output([VM,"typed","ir",a]));return p
    def assert_verified(self,r,level):
        self.assertEqual(r["status"],"VERIFIED",r);self.assertEqual(r["level"],level)
        self.assertEqual(r["precondition_status"],"sat");self.assertEqual(r["z3_sha256"],pin.Z3_SHA256)
        self.assertEqual(r["compiler_sha256"],self.pin)
    def assert_failed(self,r,level):
        self.assertEqual(r["status"],"FAILED",r);self.assertEqual(r["level"],level)
        self.assertEqual(r["precondition_status"],"sat");self.assertEqual(r["vm_sha256"],self.pin)
    def test_conditional_equivalence_checked_affine_and_cancellation(self):
        a=self.source("a","int f(int x,int y){return (x+y)-y;}")
        b=self.source("b","int f(int x,int y){return x;}")
        raw=spec([bounds(-100,100),bounds(-100,100)])
        r=self.report("equiv",a,b,raw);self.assert_verified(r,"L4")
        # Same admitted IR, normalized spec identity and query regardless of
        # source vs wire snapshots and original JSON whitespace.
        r2=self.report("equiv",self.to_ir(a),self.to_ir(b),json.dumps(json.loads(raw),indent=4).encode())
        self.assert_verified(r2,"L4");self.assertEqual(r["query_sha256"],r2["query_sha256"])
        self.assertEqual(r["canonical_spec_sha256"],r2["canonical_spec_sha256"]);self.assertNotEqual(r["spec_sha256"],r2["spec_sha256"])
        r=self.report("equiv",a,b,spec([bounds(pin.MAX,pin.MAX),bounds(1,1)]))
        self.assert_failed(r,"L4");self.assertEqual(r["args"],[str(pin.MAX),"1"])
        self.assertEqual(r["violation"],{"before":["trapped","overflow"],"after":["returned",str(pin.MAX)]})
        a=self.source("affine","int f(int x,int y){return x*3+y;}")
        b=self.source("expanded","int f(int x,int y){return x+x+x+y;}")
        self.assert_verified(self.report("equiv",a,b,raw),"L4")
        a=self.source("div","int f(int x,int y){return x/y;}")
        b=self.source("id","int f(int x,int y){return x;}")
        self.assert_verified(self.report("equiv",a,b,spec([None,bounds(1,1)])),"L4")
    def test_boolean_branch_precondition_and_counterexample(self):
        a=self.source("branch","int f(int x,bool enabled){if(enabled){return x+1;}else{return x-1;}}")
        b=self.source("plain","int f(int x,bool enabled){return x+1;}")
        true=spec([bounds(-10,10),{"equals":True}])
        self.assert_verified(self.report("equiv",a,b,true),"L4")
        false=spec([bounds(-10,10),{"equals":False}])
        r=self.report("equiv",a,b,false);self.assert_failed(r,"L4");self.assertIs(r["args"][1],False)
        self.assertNotEqual(r["violation"]["before"],r["violation"]["after"])
    def test_l3_contract_no_trap_return_constraint_and_failures(self):
        a=self.source("sum","int f(int x,int y){return x+y;}")
        pre=[bounds(-20,20),bounds(-20,20)]
        self.assert_verified(self.report("contract",a,None,spec(pre,bounds(-40,40))),"L3")
        r=self.report("contract",a,None,spec(pre,bounds(-39,39)))
        self.assert_failed(r,"L3");self.assertIn(r["violation"]["before"],[["returned","40"],["returned","-40"]])
        r=self.report("contract",a,None,spec([bounds(pin.MAX,pin.MAX),bounds(1,1)],bounds(pin.MIN,pin.MAX)))
        self.assert_failed(r,"L3");self.assertEqual(r["violation"]["before"],["trapped","overflow"])
        a=self.source("pred","bool f(int x){return x>0;}")
        self.assert_verified(self.report("contract",a,None,spec([bounds(1,20)],{"equals":True})),"L3")
        r=self.report("contract",a,None,spec([bounds(-20,0)],{"equals":True}));self.assert_failed(r,"L3")
        self.assertEqual(r["violation"]["before"],["returned",False])
    def test_invalid_contract_scope_and_pins_fail_closed(self):
        a=self.source("a","int f(int x){return x;}")
        raw=spec([bounds(0,1)],bounds(0,1))
        for bad in (spec([None],bounds(0,1)),spec([bounds(2,1)],bounds(0,1)),spec([bounds(0,1)],None),spec([{"equals":True}],bounds(0,1))):
            r=self.report("contract",a,None,bad);self.assertEqual(r["status"],"UNSUPPORTED",r)
        local=self.source("local","int f(int x){"+"".join(f"int y{i}=x;" for i in range(9))+"return y8;}")
        self.assertEqual(self.report("contract",local,None,raw)["status"],"UNSUPPORTED")
        with patch.object(s.base,"inspect_report",side_effect=AssertionError("compiler must not execute")):
            r=self.report("contract",a,None,raw,compiler_sha256="0"*64)
            self.assertEqual(r["status"],"UNKNOWN")
        badlib=self.root/"not-z3";badlib.write_bytes(b"not z3")
        with patch.object(s,"run_solver",side_effect=AssertionError("solver must not load")):
            r=self.report("contract",a,None,raw,z3_library=badlib);self.assertEqual(r["status"],"UNKNOWN")
        self.assertEqual(self.report("contract",a,None,raw,z3_library=None)["status"],"UNKNOWN")
        self.assertEqual(self.report("contract",a,None,raw,timeout=0)["status"],"UNKNOWN")
    def test_forged_solver_receipts_and_witness_constraints(self):
        a=self.source("a","int f(int x){return x+1;}")
        b=self.source("b","int f(int x){return x;}")
        raw=spec([bounds(0,1)])
        ia=self.to_ir(a).read_bytes();ib=self.to_ir(b).read_bytes()
        smt=s.query(ia,ib,"f",raw,"equiv",5000)[0]
        good={"precondition_status":"sat","status":"sat","model":[1],"query_sha256":pin.digest(smt),"z3_sha256":pin.Z3_SHA256,"z3_version":pin.Z3_VERSION}
        for change in ({"query_sha256":"0"*64},{"z3_version":"bad"},{"z3_sha256":"0"*64},{"precondition_status":"unsat"},
                       {"precondition_status":"unknown"},{"model":[2]},{"model":[True]},{"model":[]},{"status":"unsat","model":[0]}):
            with patch.object(s,"run_solver",return_value=dict(good,**change)),patch.object(s.tree,"vm_outcome",side_effect=AssertionError("invalid witness must not execute")):
                r=self.report("equiv",a,b,raw);self.assertEqual(r["status"],"UNKNOWN",r)
        # A SAT receipt with an in-bound model that does not distinguish
        # two original programs cannot claim failure even if identities match.
        smt=s.query(ia,ia,"f",raw,"equiv",5000)[0]
        with patch.object(s,"run_solver",return_value=dict(good,query_sha256=pin.digest(smt))):
            r=self.report("equiv",a,a,raw);self.assertEqual(r["status"],"UNKNOWN",r)
        with patch.object(s,"run_solver",return_value=dict(good,status="unknown",model=[])):
            r=self.report("equiv",a,b,raw);self.assertEqual(r["status"],"UNKNOWN",r)
    def test_real_cli_status_and_exact_bound_witness(self):
        a=self.source("a","int f(int x){return x+1;}")
        raw=spec([bounds(pin.MAX,pin.MAX)],bounds(-5,5));path=self.root/"spec.json";path.write_bytes(raw)
        cmd=[sys.executable,str(Path(s.__file__).resolve()),"contract",str(a),"--spec",str(path),"--function","f",
             "--compiler",VM,"--compiler-sha256",self.pin,"--z3-library",Z3]
        p=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(p.returncode,3,p.stderr)
        r=json.loads(p.stdout);self.assert_failed(r,"L3");self.assertEqual(r["args"],[str(pin.MAX)])
        self.assertEqual(r["violation"]["before"],["trapped","overflow"])

if __name__=="__main__":unittest.main()
