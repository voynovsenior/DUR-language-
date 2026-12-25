"""Actual outcome contracts: exact first trap and positional return relations."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sentinel
import sentinel_typed_precondition as s
import sentinel_module_contract as m
import verify_typed_i64_smt as pin
from test_sentinel_typed_precondition import bounds
from test_sentinel_module_contract import manifest

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def returned(value=None,relations=()):return {"outcome":"returned","value":value,"relations":list(relations)}
def trapped(kind):return {"outcome":"trapped","kind":kind}
def spec(pre,post,rels=()):
    return json.dumps({"profile":s.SPEC_OUTCOME,"preconditions":pre,"relations":list(rels),"postcondition":post}).encode()
def rel(op,i):return {"op":op,"arg":i}
class Boundary(unittest.TestCase):
    def test_strict_outcome_contract_and_comparison(self):
        for post in (None,{},trapped("panic"),dict(trapped("overflow"),value=None),returned(),returned(relations=[rel("eq",True)]),
                     returned(relations=[rel("eq",1)]),returned(relations=[rel("eq",0)]*2),returned(relations=[rel("lt",0)]*5),
                     returned(value={"equals":True}),returned(relations=[rel("bogus",0)])):
            with self.subTest(post=post),self.assertRaises(sentinel.Unknown):s.spec_parse(spec([bounds(0,1)],post),["i64"],"i64","contract")
        with self.assertRaises(sentinel.Unknown):s.spec_parse(spec([bounds(0,1)],returned(relations=[rel("eq",0)])),["i64"],"bool","contract")
        with self.assertRaises(sentinel.Unknown):s.spec_parse(spec([{"equals":True}],returned(relations=[rel("lt",0)])),["bool"],"bool","contract")
        with self.assertRaises(sentinel.Unknown):s.spec_parse(spec([None],trapped("overflow")),["i64"],"i64","contract")
        with self.assertRaises(sentinel.Unknown):s.spec_parse(spec([bounds(0,1)],trapped("overflow")),["i64"],"i64","equiv")
        p=s.outcome_constraint(returned(bounds(-2,2),[rel("le",0)]),["i64"],"i64")
        self.assertTrue(s.outcome_satisfying(("returned",1),"i64",p,[1]))
        self.assertFalse(s.outcome_satisfying(("returned",2),"i64",p,[1]))
        self.assertFalse(s.outcome_satisfying(("trapped","overflow"),"i64",p,[1]))

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def src(self,n,body):
        p=self.root/(n+".dur");p.write_text(body+"\nint main(){return 0;}\n");return p
    def report(self,a,raw,status):
        r=s.inspect("contract",a,None,raw,compiler=VM,compiler_sha256=self.sha,function="f",z3_library=Z3,timeout=5000)
        self.assertEqual(r["status"],status,r);self.assertFalse(r["certified"])
        if status in ("VERIFIED","FAILED"):
            self.assertIn("outcome_contract",r);self.assertEqual(r["precondition_status"],"sat")
        return r
    def test_exact_overflow_division_shift_traps_and_return_counterexample(self):
        a=self.src("add","int f(int x){return x+1;}")
        self.report(a,spec([bounds(pin.MAX,pin.MAX)],trapped("overflow")),"VERIFIED")
        r=self.report(a,spec([bounds(pin.MAX,pin.MAX)],trapped("division_by_zero")),"FAILED")
        self.assertEqual(r["violation"]["before"],["trapped","overflow"])
        r=self.report(a,spec([bounds(0,0)],trapped("overflow")),"FAILED")
        self.assertEqual(r["violation"]["before"],["returned","1"])
        a=self.src("div","int f(int x,int y){return x/y;}")
        self.report(a,spec([None,bounds(0,0)],trapped("division_by_zero")),"VERIFIED")
        self.report(a,spec([bounds(pin.MIN,pin.MIN),bounds(-1,-1)],trapped("overflow")),"VERIFIED")
        a=self.src("shift","int f(int x,int y){return x<<y;}")
        self.report(a,spec([None,bounds(-2,-1)],trapped("invalid_shift")),"VERIFIED")
    def test_first_trap_through_call_and_eager_local(self):
        a=self.src("mixed","int h(int x){int ignored=x+1;return x/0;} int f(int x){return h(x);}")
        self.report(a,spec([bounds(pin.MAX,pin.MAX)],trapped("overflow")),"VERIFIED")
        r=self.report(a,spec([bounds(pin.MAX,pin.MAX)],trapped("division_by_zero")),"FAILED")
        self.assertEqual(r["violation"]["before"],["trapped","overflow"])
        self.report(a,spec([bounds(0,0)],trapped("division_by_zero")),"VERIFIED")
    def test_return_relations_and_mutants(self):
        a=self.src("min","int f(int x,int y){if(x<y){return x;}else{return y;}}")
        p=returned(relations=[rel("le",0),rel("le",1)])
        self.report(a,spec([None,None],p,[{"left":0,"op":"ne","right":1}]),"VERIFIED")
        a=self.src("max","int f(int x,int y){if(x<y){return y;}else{return x;}}")
        r=self.report(a,spec([None,None],p,[{"left":0,"op":"ne","right":1}]),"FAILED")
        x,y=map(int,r["args"]);self.assertEqual(int(r["violation"]["before"][1]),max(x,y))
        a=self.src("bool","bool f(bool x,bool y){return x;}")
        self.report(a,spec([None,{"equals":False}],returned(relations=[rel("eq",0)])),"VERIFIED")
    def test_forged_solver_model_that_satisfies_outcome_refused(self):
        a=self.src("add","int f(int x){return x+1;}")
        raw=spec([bounds(pin.MAX,pin.MAX)],trapped("overflow"))
        ir=subprocess.check_output([VM,"typed","ir",a]);query=s.query(ir,None,"f",raw,"contract",5000)[0]
        fake={"precondition_status":"sat","status":"sat","model":[pin.MAX],"query_sha256":pin.digest(query),"z3_sha256":pin.Z3_SHA256,"z3_version":pin.Z3_VERSION}
        with patch.object(s,"run_solver",return_value=fake):
            r=self.report(a,raw,"UNKNOWN");self.assertIn("does not violate",r["reason"])
    def test_module_nullary_expected_trap_and_return_relation(self):
        a=self.root/"module.dur";a.write_text("int step(int x){return x+1;} int main(){return step(9223372036854775807);}")
        fs={"step":json.loads(spec([bounds(0,100)],returned(relations=[rel("gt",0)]))),
            "main":{"profile":m.NULLARY_OUTCOME,"preconditions":[],"postcondition":trapped("overflow")}}
        r=m.inspect(a,manifest(fs),compiler=VM,compiler_sha256=self.sha,z3_library=Z3)
        self.assertEqual(r["status"],"VERIFIED",r);self.assertEqual(r["coverage"]["VERIFIED"],2)
        self.assertIn("exact first arithmetic trap",r["scope"])
        fs["main"]["postcondition"]=trapped("division_by_zero")
        r=m.inspect(a,manifest(fs),compiler=VM,compiler_sha256=self.sha,z3_library=Z3)
        self.assertEqual(r["status"],"FAILED",r);main=r["functions"][0]
        self.assertEqual(main["violation"],["trapped","overflow"]);self.assertEqual(main["args"],[])
if __name__=="__main__":unittest.main()
