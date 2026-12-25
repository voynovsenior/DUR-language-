"""Independent complete L4 module equivalence receipt replay on explicit inputs."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import sys
import sentinel
import sentinel_module_equivalence as m
import sentinel_receipt_recheck as r
from test_sentinel_module_equivalence import manifest,domain,bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
class Boundary(unittest.TestCase):
    def test_strict_profile_and_explicit_mode(self):
        for raw in (b'{"profile":"dur3-sentinel-module-equivalence-report-v1","certified":false,"certificate":null,"functions":[],"functions":[]}',
                    b'{"profile":"dur3-sentinel-module-equivalence-report-v1","certified":true,"certificate":"proof"}',
                    b'{"profile":"dur3-sentinel-module-equivalence-report-v1","certified":0,"certificate":null}',
                    b'{"profile":"dur3-sentinel-module-equivalence-report-v1","certified":false,"certificate":null,"x":1e999}'):
            with self.assertRaises((sentinel.Unknown,ValueError)):r.parse_receipt(raw)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"receipt.json"
            p.write_text(json.dumps({"profile":m.PROFILE,"certified":False,"certificate":None,
                                     "before":"/bad","after":"/bad","compiler":"/bad","manifest_path":"/bad"}))
            for mode in ("typed","module-contract","module-equiv"):
                with patch.object(r.module_equiv,"inspect",side_effect=AssertionError("must not execute")):
                    self.assertEqual(r.recheck(p,Path("not-needed"),mode=mode)["status"],"UNKNOWN")

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        self.a=self.root/"match.dur";self.a.write_text("int f(int x){match(x){0=>{return 1/0;},_=>{return x;}}} int main(){return f(42);}")
        self.b=self.root/"if.dur";self.b.write_text("int f(int x){if(x==0){return 1/0;}else{return x;}} int main(){return f(42);}")
        self.bad=self.root/"mutant.dur";self.bad.write_text("int f(int x){if(x==0){return 0;}else{return x;}} int main(){return f(42);}")
        self.fs={"f":domain([bounds(-100,100)]),"main":domain([])}
        self.man=self.root/"manifest.json";self.man.write_bytes(manifest(self.fs))
        self.rec=self.root/"receipt.json"
    def tearDown(self):self.temp.cleanup()
    def make(self,after=None,raw=None):
        d=m.inspect(self.a,self.b if after is None else after,self.man.read_bytes() if raw is None else raw,
                    compiler=VM,compiler_sha256=self.sha,z3_library=Z3)
        self.rec.write_text(json.dumps(d));return d
    def check(self,expected,**kw):
        opts=dict(mode="module-equiv",after=self.b,compiler=VM,compiler_sha256=self.sha,z3_library=Z3,manifest_path=self.man);opts.update(kw)
        result=r.recheck(self.rec,self.a,**opts);self.assertEqual(result["status"],expected,result)
        self.assertFalse(result["certified"]);self.assertIsNone(result["certificate"]);return result
    def test_exact_verified_failed_actual_match_dual_vm(self):
        d=self.make();self.assertEqual(d["status"],"VERIFIED")
        v=self.check("MATCHED");self.assertEqual(v["requested_statuses"],{"L4.module":"VERIFIED","L4.function:f":"VERIFIED","L4.function:main":"VERIFIED"})
        d=self.make(self.bad);self.assertEqual(d["status"],"FAILED")
        f=d["functions"][0];self.assertEqual(f["violation"],{"before":["trapped","division_by_zero"],"after":["returned","0"]})
        v=self.check("MATCHED",after=self.bad);self.assertEqual(v["requested_statuses"]["L4.function:f"],"FAILED")
        for field in ("before","after"):
            mutated=json.loads(json.dumps(d));mutated["functions"][0]["violation"][field]=["returned","7"]
            self.rec.write_text(json.dumps(mutated));self.check("MISMATCH",after=self.bad)
    def test_changed_authorized_inputs_and_manifest(self):
        d=self.make();self.assertEqual(d["status"],"VERIFIED")
        self.check("MISMATCH",after=self.bad)
        self.fs["f"]=domain([bounds(1,100)]);self.man.write_bytes(manifest(self.fs));self.check("MISMATCH")
        self.fs.pop("main");self.man.write_bytes(manifest(self.fs));self.check("UNKNOWN")
        d=self.make();self.assertEqual(d["status"],"UNSUPPORTED");self.assertEqual(d["coverage"]["not_run"],2)
        self.check("MATCHED_INCONCLUSIVE")
        d["reason"]="changed";self.rec.write_text(json.dumps(d));self.check("UNKNOWN")
    def test_missing_authority_and_partial_failure(self):
        d=self.make(self.bad);self.assertEqual(d["status"],"FAILED")
        for opts in (dict(after=None),dict(after=self.root/"missing"),dict(compiler_sha256="0"*64),dict(z3_library=None),
                     dict(manifest_path=None),dict(spec_path=self.man),dict(function="f"),dict(budget=1)):
            self.check("UNKNOWN",**opts)
        badpin=self.root/"bad-z3";badpin.write_bytes(b"bad")
        with patch.object(r.module_equiv,"inspect",side_effect=AssertionError("bad solver pin must not execute")):
            self.check("UNKNOWN",after=self.bad,z3_library=badpin)
        self.fs["main"]={"profile":"wrong"};self.man.write_bytes(manifest(self.fs))
        d=self.make(self.bad);self.assertEqual((d["coverage"]["FAILED"],d["coverage"]["UNSUPPORTED"]),(1,1))
        self.check("MATCHED_INCONCLUSIVE",after=self.bad)
        d["functions"][0]["violation"]["after"]=["returned","1"];self.rec.write_text(json.dumps(d));self.check("UNKNOWN",after=self.bad)
    def test_forged_recomputed_summaries_and_receipt_paths(self):
        d=self.make(self.bad);self.assertEqual(d["status"],"FAILED")
        bogus=dict(d,compiler="/bad",manifest_path="/bad",after="/bad",z3_library="/bad")
        self.rec.write_text(json.dumps(bogus));self.check("MISMATCH",after=self.bad)
        self.rec.write_text(json.dumps(d))
        for bad in ("count","query","domain","domain-hash","solver","aggregate","vm","one-side","same","kind","admission","args","trap"):
            observed=json.loads(json.dumps(d))
            if bad=="count":observed["coverage"]["FAILED"]=99
            if bad=="query":observed["functions"][0]["query_sha256"]=None
            if bad=="domain":observed["functions"][0]["domain_sha256"]=None
            if bad=="domain-hash":observed["functions"][0]["domain_sha256"]="0"*64
            if bad=="solver":observed["functions"][0]["z3_version"]="bad"
            if bad=="aggregate":observed["status"]="VERIFIED"
            if bad=="vm":observed["functions"][0]["vm_sha256"]="0"*64
            if bad=="one-side":observed["functions"][0]["violation"].pop("after")
            if bad=="same":observed["functions"][0]["violation"]["after"]=observed["functions"][0]["violation"]["before"]
            if bad=="kind":observed["functions"][0]["kind"]="counterexample-replayed-on-one-VM"
            if bad=="admission":observed["after"]["admission"]="UNKNOWN"
            if bad=="args":observed["functions"][0]["args"]=["101"]
            if bad=="trap":observed["functions"][0]["violation"]["before"]=["trapped","wild"]
            with patch.object(r.module_equiv,"inspect",return_value=observed):self.check("UNKNOWN",after=self.bad)
    def test_cli_and_both_canonical_inputs(self):
        for p in (self.a,self.b):
            q=p.with_suffix(".durir");q.write_bytes(subprocess.check_output([VM,"typed","ir",p]))
        aa,bb=self.a.with_suffix(".durir"),self.b.with_suffix(".durir")
        d=m.inspect(aa,bb,self.man.read_bytes(),compiler=VM,compiler_sha256=self.sha,z3_library=Z3)
        self.assertEqual(d["status"],"VERIFIED");self.rec.write_text(json.dumps(d))
        cmd=[sys.executable,str(Path(r.__file__).resolve()),str(self.rec),str(aa),"--mode","module-equiv","--after",str(bb),
             "--manifest",str(self.man),"--compiler",VM,"--compiler-sha256",self.sha,"--z3-library",Z3]
        result=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"],"MATCHED")
        d["coverage"]["VERIFIED"]=0;self.rec.write_text(json.dumps(d))
        result=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(result.returncode,3,result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"],"MISMATCH")

if __name__=="__main__":unittest.main()
