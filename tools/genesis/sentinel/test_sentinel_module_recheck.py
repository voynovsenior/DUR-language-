"""Scoped module report replay with explicit authority and complete-coverage guards."""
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
import sentinel_module_contract as m
import sentinel_receipt_recheck as r
from test_sentinel_module_contract import c,manifest,bounds

VM=os.getenv("GENESIS_SENTINEL_DUR")
Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
class Boundary(unittest.TestCase):
    def test_strict_module_receipt_and_mode(self):
        for raw in (b'{"profile":"dur3-sentinel-module-contract-report-v1","certified":false,"certificate":null,"functions":[],"functions":[]}',
                    b'{"profile":"dur3-sentinel-module-contract-report-v1","certified":true,"certificate":"proof"}',
                    b'{"profile":"dur3-sentinel-module-contract-report-v1","certified":0,"certificate":null}',
                    b'{"profile":"dur3-sentinel-module-contract-report-v1","certified":false,"certificate":null,"x":1e999}'):
            with self.assertRaises((sentinel.Unknown,ValueError)):r.parse_receipt(raw)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"receipt.json"
            p.write_text(json.dumps({"profile":m.PROFILE,"certified":False,"certificate":None,
                                     "compiler":"/untrusted","manifest_path":"/untrusted","z3_library":"/untrusted"}))
            for opts in (dict(mode="typed"),dict(mode="conditional-contract"),dict(mode="module-contract")):
                with patch.object(r.module,"inspect",side_effect=AssertionError("must not execute")):
                    result=r.recheck(p,Path("not-needed"),**opts)
                self.assertEqual(result["status"],"UNKNOWN")

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.sha=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
        self.src=self.root/"module.dur";self.src.write_text("int step(int x){return x+1;} int main(){return step(41);}")
        self.fs={"step":c([bounds(0,100)],bounds(1,101)),"main":c([],bounds(42,42))}
        self.man=self.root/"manifest.json";self.man.write_bytes(manifest(self.fs))
        self.receipt=self.root/"receipt.json"
    def tearDown(self):self.temp.cleanup()
    def make(self,raw=None):
        d=m.inspect(self.src,self.man.read_bytes() if raw is None else raw,compiler=VM,compiler_sha256=self.sha,z3_library=Z3)
        self.receipt.write_text(json.dumps(d));return d
    def check(self,expected,**kw):
        opts=dict(mode="module-contract",compiler=VM,compiler_sha256=self.sha,z3_library=Z3,manifest_path=self.man);opts.update(kw)
        result=r.recheck(self.receipt,self.src,**opts);self.assertEqual(result["status"],expected,result)
        self.assertFalse(result["certified"]);self.assertIsNone(result["certificate"]);return result
    def test_exact_verified_failed_and_mutant_receipts(self):
        doc=self.make();self.assertEqual(doc["status"],"VERIFIED")
        v=self.check("MATCHED");self.assertEqual(v["requested_statuses"],{"L3.module":"VERIFIED","L3.function:main":"VERIFIED","L3.function:step":"VERIFIED"})
        for mutant in ("count","query","inventory","drop"):
            d=json.loads(json.dumps(doc))
            if mutant=="count":d["coverage"]["VERIFIED"]=1
            if mutant=="query":d["functions"][0]["query_sha256"]="0"*64
            if mutant=="inventory":d["inventory"].append("ghost")
            if mutant=="drop":d["functions"].pop()
            self.receipt.write_text(json.dumps(d));self.check("MISMATCH")
        self.fs["main"]=c([],bounds(41,41));self.man.write_bytes(manifest(self.fs));doc=self.make()
        self.assertEqual(doc["status"],"FAILED");self.check("MATCHED")
        d=json.loads(json.dumps(doc));d["functions"][0]["vm_sha256"]="0"*64;self.receipt.write_text(json.dumps(d));self.check("MISMATCH")
    def test_manifest_explicit_changed_and_unsupported_incomplete(self):
        doc=self.make();self.assertEqual(doc["status"],"VERIFIED")
        self.fs["main"]=c([],bounds(41,41));self.man.write_bytes(manifest(self.fs))
        self.check("MISMATCH") # different independently authorized manifest, not tamper attribution
        self.fs.pop("main");self.man.write_bytes(manifest(self.fs))
        self.check("UNKNOWN") # changed invalid manifest cannot prove mismatch
        d=self.make();self.assertEqual(d["status"],"UNSUPPORTED");self.assertEqual(d["coverage"]["not_run"],2)
        self.check("MATCHED_INCONCLUSIVE")
        d["reason"]="invented";self.receipt.write_text(json.dumps(d));self.check("UNKNOWN")
    def test_incomplete_failure_and_missing_authority(self):
        self.fs["main"]=c([],bounds(41,41));self.fs["step"]={"profile":"bad"}
        self.man.write_bytes(manifest(self.fs));d=self.make();self.assertEqual(d["status"],"FAILED")
        self.assertEqual((d["coverage"]["FAILED"],d["coverage"]["UNSUPPORTED"]),(1,1))
        self.check("MATCHED_INCONCLUSIVE")
        d["functions"][0]["violation"]=["returned","1"];self.receipt.write_text(json.dumps(d));self.check("UNKNOWN")
        for opts in (dict(compiler_sha256="0"*64),dict(z3_library=None),dict(manifest_path=None),
                     dict(function="step"),dict(spec_path=self.man),dict(after=self.src),dict(budget=1)):
            self.check("UNKNOWN",**opts)
        bad=self.root/"bad-z3";bad.write_bytes(b"bad")
        with patch.object(r.module,"inspect",side_effect=AssertionError("wrong solver pin must not execute")):
            self.check("UNKNOWN",z3_library=bad)
    def test_allegation_not_authority_and_forged_recomputed_nonconclusive(self):
        doc=self.make();alleged=dict(doc,compiler="/bad",manifest_path="/bad",z3_library="/bad")
        self.receipt.write_text(json.dumps(alleged));self.check("MISMATCH")
        self.receipt.write_text(json.dumps(doc))
        for bad in ("count","query","solver","aggregate"):
            d=json.loads(json.dumps(doc))
            if bad=="count":d["coverage"]["VERIFIED"]=99
            if bad=="query":d["functions"][0]["query_sha256"]=None
            if bad=="solver":d["functions"][0]["z3_version"]="bad"
            if bad=="aggregate":d["status"]="FAILED"
            with patch.object(r.module,"inspect",return_value=d):self.check("UNKNOWN")
    def test_cli_exit_codes_and_manifest_path(self):
        self.make()
        cmd=[sys.executable,str(Path(r.__file__).resolve()),str(self.receipt),str(self.src),
             "--mode","module-contract","--compiler",VM,"--compiler-sha256",self.sha,
             "--z3-library",Z3,"--manifest",str(self.man)]
        result=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"],"MATCHED")
        self.fs["main"]=c([],bounds(41,41));self.man.write_bytes(manifest(self.fs))
        result=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(result.returncode,3,result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"],"MISMATCH")
        self.man.write_bytes(manifest({}));result=subprocess.run(cmd,capture_output=True,check=False)
        self.assertEqual(result.returncode,2,result.stderr);self.assertEqual(json.loads(result.stdout)["status"],"UNKNOWN")

if __name__=="__main__":unittest.main()
