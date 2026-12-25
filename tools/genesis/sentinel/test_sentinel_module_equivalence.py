"""Actual L4 module equivalence, range-loop/SSA/branch transformations and negative controls."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sentinel
import sentinel_module_equivalence as m
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin
from test_conditional_scalar_calls import wire
from test_sentinel_typed_precondition import bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def domain(pre,rels=None):
    if not pre:return {"profile":m.NULLARY,"preconditions":[]}
    d={"profile":s.SPEC if rels is None else s.SPEC_REL,"preconditions":pre}
    if rels is not None:d["relations"]=rels
    return d
def manifest(fs):return json.dumps({"profile":m.MANIFEST,"functions":fs}).encode()

class Boundary(unittest.TestCase):
    def test_inventory_and_manifest_exact(self):
        f={"f":(["i64"],"i64",["arg 0","ret"])}
        a=wire(f);b=wire({"f":(["bool"],"bool",["arg 0","ret"])})
        with self.assertRaises(sentinel.Unknown):m.inventory(a,b)
        with self.assertRaises(sentinel.Unknown):m.inventory(a,wire(dict(f,z=([],"i64",["const 0","ret"]))))
        entries,_=m.inventory(a,a)
        for raw in (manifest({"f":domain([bounds(0,1)])}),manifest({"f":domain([bounds(0,1)]),"main":domain([]),"z":domain([])}),
                    b'{"profile":"dur3-module-equivalence-manifest-v1","functions":{},"functions":{}}'):
            with self.assertRaises(sentinel.Unknown):m.manifest_parse(raw,entries)
        with self.assertRaises(sentinel.Unknown):m.spec_parse(json.dumps(domain([])).encode(),["i64"],"i64")

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def src(self,n,body):
        p=self.root/(n+".dur");p.write_text(body);return p
    def report(self,a,b,fs,status,**kw):
        opts=dict(compiler=VM,compiler_sha256=self.sha,z3_library=Z3,timeout=5000);opts.update(kw)
        r=m.inspect(a,b,manifest(fs),**opts)
        self.assertEqual(r["status"],status,r);self.assertFalse(r["certified"])
        return r
    def test_actual_bounded_range_unroll_to_constant_and_mutants(self):
        a=self.src("loop","int twice(int x){return x*2;} int main(){mut int sum=30;for(int i in 1..4){sum+=twice(i);}return sum;}")
        b=self.src("optimized","int twice(int x){return x*2;} int main(){return 42;}")
        domains={"twice":domain([bounds(-100,100)]),"main":domain([])}
        r=self.report(a,b,domains,"VERIFIED");self.assertEqual(r["coverage"]["VERIFIED"],2)
        self.assertGreater(r["expanded_operations"]["before"],r["expanded_operations"]["after"])
        ir_a=a.with_suffix(".durir");ir_b=b.with_suffix(".durir")
        for p,q in ((a,ir_a),(b,ir_b)):q.write_bytes(subprocess.check_output([VM,"typed","ir",p]))
        self.assertNotEqual(ir_a.read_bytes(),ir_b.read_bytes())
        rr=self.report(ir_a,ir_b,domains,"VERIFIED")
        self.assertEqual([x["query_sha256"] for x in r["functions"]],[x["query_sha256"] for x in rr["functions"]])
        mutant=self.src("mutant","int twice(int x){return x*3;} int main(){mut int sum=30;for(int i in 1..4){sum+=twice(i);}return sum;}")
        r=self.report(mutant,b,domains,"FAILED");self.assertEqual(r["coverage"]["FAILED"],2)
        self.assertEqual(r["functions"][0]["violation"],{"before":["returned","48"],"after":["returned","42"]})
    def test_actual_selected_branch_inversion_and_relations(self):
        a=self.src("branch","int f(int x,int y,bool e){if(e){return x+y;}else{return x-y;}} int main(){return f(40,2,true);}")
        b=self.src("inverted","int f(int x,int y,bool e){if(!e){return x-y;}else{return x+y;}} int main(){return f(40,2,true);}")
        domains={"f":domain([None,None,None],[{"left":0,"op":"ne","right":1}]),"main":domain([])}
        self.report(a,b,domains,"VERIFIED")
        mutant=self.src("wrong","int f(int x,int y,bool e){if(!e){return x+y;}else{return x-y;}} int main(){return f(40,2,true);}")
        r=self.report(a,mutant,domains,"FAILED");self.assertEqual(r["coverage"]["FAILED"],2)
    def test_no_assumption_on_callee_and_first_trap_difference(self):
        a=self.src("a","int h(int x){return (x+1)-1;} int main(){return h(9223372036854775807);}")
        b=self.src("b","int h(int x){return x;} int main(){return h(9223372036854775807);}")
        r=self.report(a,b,{"h":domain([bounds(-100,100)]),"main":domain([])},"FAILED")
        self.assertEqual(r["coverage"]["VERIFIED"],1);self.assertEqual(next(row for row in r["functions"] if row["function"]=="main")["violation"],{"before":["trapped","overflow"],"after":["returned",str(pin.MAX)]})
        a=self.src("eager","int h(int x){int unused=x+1;return x/0;} int main(){return h(9223372036854775807);}")
        b=self.src("dropped","int h(int x){return x/0;} int main(){return h(9223372036854775807);}")
        r=self.report(a,b,{"h":domain([bounds(0,0)]),"main":domain([])},"FAILED")
        self.assertEqual(next(row for row in r["functions"] if row["function"]=="main")["violation"],{"before":["trapped","overflow"],"after":["trapped","division_by_zero"]})
    def test_actual_match_to_conditional_tree(self):
        a=self.src("match","int scrut(int n){return n;} int choose(int n){match(scrut(n)){ -9223372036854775808=>{return 42;}, -1=>{return 41;}, 0=>{return 1/0;}, _=>{return 7;}}} int main(){return choose(-1);}")
        b=self.src("if","int scrut(int n){return n;} int choose(int n){int t=scrut(n);if(t==-9223372036854775808){return 42;}else{if(t==-1){return 41;}else{if(t==0){return 1/0;}else{return 7;}}}} int main(){return choose(-1);}")
        fs={"scrut":domain([bounds(pin.MIN,pin.MAX-1)]),"choose":domain([bounds(pin.MIN,pin.MAX-1)]),"main":domain([])}
        r=self.report(a,b,fs,"VERIFIED");self.assertEqual(r["coverage"]["VERIFIED"],3)
        mutant=self.src("mutant","int scrut(int n){return n;} int choose(int n){match(scrut(n)){ -9223372036854775808=>{return 42;}, -1=>{return 41;}, 0=>{return 0;}, _=>{return 7;}}} int main(){return choose(-1);}")
        r=self.report(a,mutant,fs,"FAILED");self.assertEqual(r["coverage"]["FAILED"],1)
        choose=r["functions"][0];self.assertEqual(choose["function"],"choose");self.assertEqual(choose["args"],["0"])
        self.assertEqual(choose["violation"],{"before":["trapped","division_by_zero"],"after":["returned","0"]})
    def test_inventory_mismatch_missing_manifest_and_pins(self):
        a=self.src("a","int f(int x){return x;} int main(){return f(2);}")
        b=self.src("b","int f(int x){return x;} int main(){return 2;} int extra(){return 0;}")
        fs={"f":domain([bounds(0,2)]),"main":domain([])}
        with patch.object(m,"run_solver",side_effect=AssertionError("invalid inventory or pins must not execute")):
            self.report(a,b,fs,"UNSUPPORTED")
            r=self.report(a,a,{"main":domain([])},"UNSUPPORTED");self.assertEqual(r["coverage"]["not_run"],2)
            self.report(a,a,fs,"UNKNOWN",compiler_sha256="0"*64)
            self.report(a,a,fs,"UNKNOWN",z3_library=None)
        fs["f"]=domain([None])
        r=self.report(a,a,fs,"UNSUPPORTED");self.assertEqual(r["coverage"]["VERIFIED"],1)
    def test_counterexample_requires_both_original_vm_replays(self):
        a=self.src("a","int f(int x){return x+1;} int main(){return 0;}")
        b=self.src("b","int f(int x){return x;} int main(){return 0;}")
        fs={"f":domain([bounds(0,0)]),"main":domain([])}
        r=self.report(a,b,fs,"FAILED");self.assertEqual(r["coverage"]["FAILED"],1)
        real=m.tree.vm_outcome
        def wrong(blob,ir,name,args,result):
            if name=="f":return ("returned",1)
            return real(blob,ir,name,args,result)
        with patch.object(m.tree,"vm_outcome",side_effect=wrong):
            r=self.report(a,b,fs,"UNKNOWN");self.assertEqual(r["coverage"]["UNKNOWN"],1)
if __name__=="__main__":unittest.main()
