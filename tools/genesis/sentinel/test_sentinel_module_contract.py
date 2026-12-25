"""Actual full bounded module coverage and original VM counterexamples."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sentinel
import conditional_scalar_calls as calls
import sentinel_module_contract as m
import sentinel_typed_precondition as s
import verify_typed_i64_smt as pin
from test_conditional_scalar_calls import wire
from test_sentinel_typed_precondition import bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def c(pre,post,rels=None):
    if not pre:return {"profile":m.NULLARY,"preconditions":[],"postcondition":post}
    doc={"profile":s.SPEC if rels is None else s.SPEC_REL,"preconditions":pre,"postcondition":post}
    if rels is not None:doc["relations"]=rels
    return doc
def manifest(fs):return json.dumps({"profile":m.MANIFEST,"functions":fs}).encode()

class Boundary(unittest.TestCase):
    def test_graph_every_function_and_limits(self):
        f={"a":(["i64"],"i64",["arg 0","ret"]),"f":(["i64"],"i64",["arg 0","call 0","ret"]),"z":(["bool"],"bool",["arg 0","ret"])}
        ir=wire(f);fs=calls.parse(ir,None,whole=True)
        self.assertEqual(list(fs),["a","f","main","z"])
        self.assertEqual(fs["f"][2]["expanded"],5)
        for bad in (ir.replace(b"call 0",b"call 1"),ir.replace(b"call 0",b"call 2"),
                    ir.replace(b"fn z 0 1 bool p0:bool\narg 0\nret",b"fn z 0 1 bool p0:bool\narg 0\ncall 3\nret")):
            with self.assertRaises(sentinel.Unknown):calls.parse(bad,None,whole=True)
        # Whole graph admits unreachable but individually covered leaf. Legacy
        # selected entry does not silently widen its inventory.
        with self.assertRaises(sentinel.Unknown):calls.parse(ir,"f")
        for raw in (manifest({"a":{}}),manifest(dict.fromkeys(fs,{} )|{"extra":{}}),b'{"profile":"dur3-module-contract-manifest-v1","functions":{},"functions":{}}'):
            with self.assertRaises(sentinel.Unknown):m.manifest_parse(raw,fs)
        with self.assertRaises(sentinel.Unknown):m.contract_spec(json.dumps(c([],bounds(0,0))).encode(),["i64"],"i64")

@unittest.skipUnless(VM and Z3,"actual pinned solver and VM required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def src(self,n,body):
        p=self.root/(n+".dur");p.write_text(body);return p
    def report(self,src,fs,status,**kw):
        opts=dict(compiler=VM,compiler_sha256=self.sha,z3_library=Z3,timeout=5000);opts.update(kw)
        r=m.inspect(src,manifest(fs),**opts)
        self.assertEqual(r["status"],status,r);self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
        return r
    def good(self):
        src=self.src("good","int step(int x){return x+1;} int inc2(int x){int t=step(x);return step(t);} bool order(int a,int b){return a<=b;} int main(){return inc2(40);}")
        fs={"step":c([bounds(0,100)],bounds(1,101)), "inc2":c([bounds(0,99)],bounds(2,101)),
            "order":c([None,None],{"equals":True},[{"left":0,"op":"le","right":1}]),
            "main":c([],bounds(42,42))}
        return src,fs
    def test_actual_whole_module_and_nontrivial_main(self):
        src,fs=self.good();r=self.report(src,fs,"VERIFIED")
        self.assertEqual(r["inventory"],["inc2","main","order","step"])
        self.assertEqual(r["coverage"],{"total":4,"not_run":0,"VERIFIED":4,"FAILED":0,"UNKNOWN":0,"UNSUPPORTED":0})
        self.assertTrue(all(x["precondition_status"]=="sat" for x in r["functions"]))
        main=next(x for x in r["functions"] if x["function"]=="main")
        self.assertEqual(main["precondition_witness"],[]);self.assertGreater(main["expanded_operations"],2)
        ir=src.with_suffix(".durir");ir.write_bytes(subprocess.check_output([VM,"typed","ir",src]))
        r2=self.report(ir,fs,"VERIFIED")
        self.assertEqual([x["query_sha256"] for x in r["functions"]],[x["query_sha256"] for x in r2["functions"]])
    def test_mutated_unreachable_function_and_nullary_main(self):
        src,fs=self.good();fs["order"]=c([None,None],{"equals":False},[{"left":0,"op":"le","right":1}])
        r=self.report(src,fs,"FAILED");self.assertEqual(r["coverage"]["FAILED"],1);self.assertEqual(r["coverage"]["VERIFIED"],3)
        f=next(x for x in r["functions"] if x["function"]=="order");self.assertEqual(f["violation"],["returned",True]);self.assertEqual(f["vm_sha256"],self.sha)
        src,fs=self.good();fs["main"]=c([],bounds(41,41))
        r=self.report(src,fs,"FAILED");f=next(x for x in r["functions"] if x["function"]=="main")
        self.assertEqual(f["args"],[]);self.assertEqual(f["violation"],["returned","42"])
    def test_callee_precondition_not_assumed_and_first_trap(self):
        src=self.src("trap","int step(int x){return x+1;} int main(){return step(9223372036854775807);}")
        r=self.report(src,{"step":c([bounds(0,5)],bounds(1,6)),"main":c([],bounds(pin.MIN,pin.MAX))},"FAILED")
        f=next(x for x in r["functions"] if x["function"]=="main")
        self.assertEqual(f["violation"],["trapped","overflow"]);self.assertEqual(r["coverage"]["VERIFIED"],1)
    def test_exact_inventory_and_invalid_pins(self):
        src,fs=self.good();missing=dict(fs);missing.pop("order")
        with patch.object(m,"run_solver",side_effect=AssertionError("missing inventory cannot invoke solver")):
            r=self.report(src,missing,"UNSUPPORTED");self.assertEqual(r["coverage"]["not_run"],4)
            self.report(src,fs,"UNKNOWN",z3_library=None)
            self.report(src,fs,"UNKNOWN",compiler_sha256="0"*64)
        fs["order"]=c([None,None],{"equals":True},[{"left":0,"op":"lt","right":1},{"left":1,"op":"lt","right":0}])
        r=self.report(src,fs,"UNSUPPORTED");self.assertEqual(r["coverage"]["UNSUPPORTED"],1);self.assertEqual(r["coverage"]["VERIFIED"],3)
    def test_solver_receipt_unknown_not_false_coverage(self):
        src,fs=self.good()
        real=m.run_solver
        def mutant(ir,fn,raw,lib,timeout):
            if fn=="main":
                r=real(ir,fn,raw,lib,timeout);return dict(r,query_sha256="0"*64)
            return real(ir,fn,raw,lib,timeout)
        with patch.object(m,"run_solver",side_effect=mutant):
            r=self.report(src,fs,"UNKNOWN")
        self.assertEqual(r["coverage"]["UNKNOWN"],1);self.assertEqual(r["coverage"]["VERIFIED"],3)
if __name__=="__main__":unittest.main()
