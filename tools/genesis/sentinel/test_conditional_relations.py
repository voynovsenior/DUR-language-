"""Nonvacuous relational argument contracts and actual Z3/VM evidence."""
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import sentinel
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin
from test_sentinel_typed_precondition import bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def rel(i,op,j):return {"left":i,"op":op,"right":j}
def spec(pre,rels,post=...):
    doc={"profile":s.SPEC_REL,"preconditions":pre,"relations":rels}
    if post is not ...:doc["postcondition"]=post
    return json.dumps(doc).encode()

class Boundary(unittest.TestCase):
    def test_strict_relation_wire_and_contradiction(self):
        for rels in ([],[rel(0,"eq",0)],[rel(True,"eq",1)],[rel(0,"eq",-1)],
                     [rel(0,"eq",2)],[rel(0,"EQ",1)],[rel(0,[],1)],
                     [dict(rel(0,"eq",1),extra=0)],[{"left":0,"op":"eq"}],
                     [rel(0,"eq",1)]*2,[rel(0,"eq",1)]*5,
                     [rel(0,"lt",1),rel(1,"le",0)]):
            with self.subTest(rels=rels),self.assertRaises(sentinel.Unknown):s.spec_parse(spec([None,None],rels),["i64","i64"],"i64","equiv")
        for ts,rels in ((["i64","bool"],[rel(0,"eq",1)]),(["bool","bool"],[rel(0,"lt",1)])):
            with self.assertRaises(sentinel.Unknown):s.spec_parse(spec([None,None],rels),ts,"bool","equiv")
        with self.assertRaises(sentinel.Unknown):
            s.spec_parse(spec([bounds(5,6),bounds(1,2)],[rel(0,"lt",1)]),["i64","i64"],"i64","equiv")
        self.assertEqual(s.spec_parse(spec([None,None],[rel(0,"lt",1)]),["i64","i64"],"i64","equiv")[2],[pin.MIN,pin.MIN+1])
        self.assertEqual(s.spec_parse(spec([bounds(pin.MAX-1,pin.MAX),bounds(pin.MAX,pin.MAX)],[rel(0,"lt",1)]),["i64","i64"],"i64","equiv")[2],[pin.MAX-1,pin.MAX])
    def test_constructive_witness_independent_exhaustion(self):
        rng=random.Random(2364)
        ops={"eq":lambda a,b:a==b,"ne":lambda a,b:a!=b,"lt":lambda a,b:a<b,
             "le":lambda a,b:a<=b,"gt":lambda a,b:a>b,"ge":lambda a,b:a>=b}
        for _ in range(400):
            n=rng.randrange(2,5);types=["i64"]*n
            intervals=[tuple(sorted(rng.sample(range(-4,5),2))) for _ in range(n)]
            rels=[]
            for _ in range(rng.randrange(1,5)):
                i,j=rng.sample(range(n),2);r=(i,rng.choice(list(ops)),j)
                if r not in rels:rels.append(r)
            valid=lambda v:all(ops[op](v[i],v[j]) for i,op,j in rels)
            expected=any(valid(v) for v in itertools.product(*(range(lo,hi+1) for lo,hi in intervals)))
            try:w=s.relation_witness(types,intervals,rels)
            except sentinel.Unknown:self.assertFalse(expected,(intervals,rels))
            else:
                self.assertTrue(expected and valid(w) and all(lo<=x<=hi for x,(lo,hi) in zip(w,intervals)))
        types=["i64"]*4
        self.assertEqual(s.relation_witness(types,[None]*4,[(0,"lt",1),(1,"lt",2),(2,"lt",3)]),[pin.MIN+i for i in range(4)])
        self.assertEqual(s.relation_witness(["bool","bool"],[None,None],[(0,"ne",1)]),[False,True])

@unittest.skipUnless(VM and Z3,"actual pinned solver and VM required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def src(self,n,body):
        p=self.root/(n+".dur");p.write_text(body+"\nint main(){return 0;}\n");return p
    def report(self,mode,a,b,raw,status):
        r=s.inspect(mode,a,b,raw,compiler=VM,compiler_sha256=self.sha,function="f",z3_library=Z3,timeout=5000)
        self.assertEqual(r["status"],status,r);self.assertFalse(r["certified"])
        if status in ("VERIFIED","FAILED"):
            self.assertIn("argument_relations",r);self.assertEqual(r["precondition_status"],"sat")
        return r
    def test_ordered_checked_division_remainder(self):
        a=self.src("a","int f(int x,int y){return x%y;}")
        b=self.src("b","int f(int x,int y){return x;}")
        self.report("equiv",a,b,spec([bounds(0,15),bounds(1,16)],[rel(0,"lt",1)]),"VERIFIED")
        r=self.report("equiv",a,b,spec([bounds(1,15),bounds(1,16)],[rel(0,"eq",1)]),"FAILED")
        self.assertEqual(r["args"][0],r["args"][1]);self.assertEqual(r["violation"]["before"],["returned","0"])
        a=self.src("div","int f(int x,int y){return x/y;}")
        b=self.src("one","int f(int x,int y){return 1;}")
        self.report("equiv",a,b,spec([bounds(1,16),bounds(1,16)],[rel(0,"eq",1)]),"VERIFIED")
        r=self.report("equiv",a,b,spec([bounds(0,16),bounds(0,16)],[rel(0,"eq",1)]),"FAILED")
        self.assertEqual(r["args"],["0","0"]);self.assertEqual(r["violation"]["before"],["trapped","division_by_zero"])
    def test_ordered_branch_contract_and_bool_relation(self):
        a=self.src("a","bool f(int x,int y){return x<=y;}")
        self.report("contract",a,None,spec([None,None],[rel(0,"lt",1)],{"equals":True}),"VERIFIED")
        r=self.report("contract",a,None,spec([None,None],[rel(0,"gt",1)],{"equals":True}),"FAILED")
        x,y=map(int,r["args"]);self.assertGreater(x,y);self.assertEqual(r["violation"]["before"],["returned",False])
        a=self.src("min","int f(int x,int y){if(x<y){return x;}else{return y;}}")
        b=self.src("id","int f(int x,int y){return x;}")
        self.report("equiv",a,b,spec([None,None],[rel(0,"le",1)]),"VERIFIED")
        a=self.src("bool","bool f(bool x,bool y){return x!=y;}")
        self.report("contract",a,None,spec([None,None],[rel(0,"ne",1)],{"equals":True}),"VERIFIED")
    def test_contradiction_and_forged_in_range_model(self):
        a=self.src("a","int f(int x,int y){return x;}")
        b=self.src("b","int f(int x,int y){return y;}")
        with patch.object(s,"run_solver",side_effect=AssertionError("contradiction must not invoke solver")):
            self.report("equiv",a,b,spec([None,None],[rel(0,"lt",1),rel(1,"le",0)]),"UNSUPPORTED")
        raw=spec([bounds(0,10),bounds(0,10)],[rel(0,"lt",1)])
        ia=subprocess.check_output([VM,"typed","ir",a]);ib=subprocess.check_output([VM,"typed","ir",b])
        query=s.query(ia,ib,"f",raw,"equiv",5000)[0]
        fake={"precondition_status":"sat","status":"sat","model":[8,1],"query_sha256":pin.digest(query),"z3_sha256":pin.Z3_SHA256,"z3_version":pin.Z3_VERSION}
        with patch.object(s,"run_solver",return_value=fake),patch.object(s.tree,"vm_outcome",side_effect=AssertionError("invalid relational witness must not execute")):
            r=self.report("equiv",a,b,raw,"UNKNOWN");self.assertIn("precondition",r["reason"])

if __name__=="__main__":unittest.main()
