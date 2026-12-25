"""Actual canonical conditional L3/L4 report replay; receipt data never authority."""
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
import sentinel_receipt_recheck as s
import sentinel_typed_precondition as c
import verify_typed_i64_smt as pin

VM=os.getenv("GENESIS_SENTINEL_DUR");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
def bounds(lo,hi):return {"min":str(lo),"max":str(hi)}
def spec(pre,post=...):
    v={"profile":c.SPEC,"preconditions":pre}
    if post is not ...:v["postcondition"]=post
    return json.dumps(v).encode()

class Boundary(unittest.TestCase):
    def test_conditional_receipt_strict_json(self):
        for raw in (b'{"profile":"dur3-sentinel-conditional-report-v1","certified":false,"certificate":null,"status":"VERIFIED","status":"FAILED"}',
                    b'{"profile":"dur3-sentinel-conditional-report-v1","certified":true,"certificate":"proof"}',
                    b'{"profile":"dur3-sentinel-conditional-report-v1","certified":0,"certificate":null}',
                    b'{"profile":"dur3-sentinel-conditional-report-v1","certified":false,"certificate":null,"x":1e999}',
                    b'{"profile":"dur3-sentinel-conditional-report-v1","certified":false}',
                    b" "*(s.MAX_RECEIPT+1)):
            with self.subTest(raw=raw[:90]),self.assertRaises((sentinel.Unknown,ValueError)):
                s.parse_receipt(raw)
    def test_conditional_mode_never_comes_from_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"receipt.json"
            p.write_text(json.dumps({"profile":c.REPORT,"mode":"contract","level":"L3","certified":False,"certificate":None,
                                     "compiler":"/untrusted","spec_path":"/untrusted","z3_library":"/untrusted"}))
            for opts in (dict(mode="typed"),dict(mode="conditional-equiv"),dict(mode="conditional-contract")):
                with patch.object(s.conditional,"inspect",side_effect=AssertionError("must not execute")):
                    r=s.recheck(p,Path("not-needed"),**opts)
                self.assertEqual(r["status"],"UNKNOWN")

@unittest.skipUnless(VM and Z3,"actual pinned compiler/solver required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self):self.temp.cleanup()
    def source(self,name,body):
        p=self.root/(name+".dur");p.write_text(body+"\nint main(){return 0;}\n");return p
    def report(self,mode,a,b,raw):
        r=c.inspect(mode,a,b,raw,compiler=Path(VM),compiler_sha256=self.pin,function="f",z3_library=Path(Z3),timeout=5000)
        self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"]);return r
    def receipt(self,doc):
        p=self.root/"receipt.json";p.write_text(json.dumps(doc,indent=2));return p
    def specfile(self,raw):
        p=self.root/"spec.json";p.write_bytes(raw);return p
    def replay(self,doc,a,b,raw,**extra):
        mode="conditional-contract" if b is None else "conditional-equiv"
        opts=dict(mode=mode,compiler=Path(VM),compiler_sha256=self.pin,function="f",
                  after=b,z3_library=Path(Z3),timeout=5000,spec_path=self.specfile(raw))
        opts.update(extra)
        r=s.recheck(self.receipt(doc),a,**opts);self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"]);return r
    def test_l3_exact_verified_failure_and_mutations(self):
        a=self.source("sum","int f(int x,int y){return x+y;}")
        pre=[bounds(-20,20),bounds(-20,20)]
        for raw,status in ((spec(pre,bounds(-40,40)),"VERIFIED"),(spec(pre,bounds(-39,39)),"FAILED")):
            doc=self.report("contract",a,None,raw);self.assertEqual(doc["status"],status,doc)
            r=self.replay(doc,a,None,raw)
            self.assertEqual((r["status"],r["requested_statuses"]),("MATCHED",{"L3":status}),r)
            self.assertEqual(r["receipt_canonical_sha256"],r["recomputed_canonical_sha256"])
            for altered in (dict(doc,status="FAILED" if status=="VERIFIED" else "VERIFIED"),
                            dict(doc,query_sha256="0"*64),dict(doc,canonical_spec_sha256="0"*64),
                            dict(doc,spec={"profile":c.SPEC,"preconditions":[None,None],"postcondition":bounds(0,0)})):
                result=self.replay(altered,a,None,raw);self.assertEqual(result["status"],"MISMATCH",result)
            if status=="FAILED":
                result=self.replay(dict(doc,args=["1000","1000"]),a,None,raw);self.assertEqual(result["status"],"MISMATCH",result)
    def test_l4_exact_verified_failure_and_changed_explicit_spec(self):
        a=self.source("cancellation","int f(int a,int b){return (a+b)-b;}")
        b=self.source("id","int f(int a,int b){return a;}")
        equal=spec([bounds(-100,100),bounds(-100,100)])
        trap=spec([bounds(pin.MAX,pin.MAX),bounds(1,1)])
        for raw,status in ((equal,"VERIFIED"),(trap,"FAILED")):
            doc=self.report("equiv",a,b,raw);self.assertEqual(doc["status"],status,doc)
            r=self.replay(doc,a,b,raw);self.assertEqual((r["status"],r["requested_statuses"]),("MATCHED",{"L4":status}),r)
            modified=json.dumps(json.loads(raw),indent=4).encode()
            r=self.replay(doc,a,b,modified);self.assertEqual(r["status"],"MISMATCH",r)
            self.assertEqual(r["recomputed"]["canonical_spec_sha256"],doc["canonical_spec_sha256"])
            self.assertNotEqual(r["recomputed"]["spec_sha256"],doc["spec_sha256"])
            r=self.replay(doc,a,b,trap if status=="VERIFIED" else equal);self.assertEqual(r["status"],"MISMATCH",r)
            self.assertNotEqual(r["recomputed"]["canonical_spec_sha256"],doc["canonical_spec_sha256"])
    def test_receipt_paths_not_authority_and_missing_pins(self):
        a=self.source("identity","int f(int x){return x;}")
        raw=spec([bounds(0,1)],bounds(0,1));doc=self.report("contract",a,None,raw)
        self.assertEqual(doc["status"],"VERIFIED")
        alleged=dict(doc,compiler="/untrusted",spec_path="/untrusted",z3_library="/untrusted",function="untrusted")
        with patch.object(s.conditional,"inspect",wraps=c.inspect) as invoked:
            r=self.replay(alleged,a,None,raw)
        self.assertEqual(r["status"],"MISMATCH")
        positional,kw=invoked.call_args
        self.assertEqual(positional,("contract",a,None,raw));self.assertEqual(kw["compiler"],Path(VM));self.assertEqual(kw["function"],"f")
        self.assertNotEqual(str(kw["z3_library"]),"/untrusted")
        badlib=self.root/"bad-so";badlib.write_bytes(b"bad")
        for extra in (dict(spec_path=None),dict(z3_library=None),dict(z3_library=badlib),dict(compiler_sha256=None),dict(mode="conditional-equiv")):
            with patch.object(s.conditional,"inspect",side_effect=AssertionError("missing or wrong authority must not execute")):
                r=self.replay(doc,a,None,raw,**extra)
            self.assertEqual(r["status"],"UNKNOWN",r)
        r=self.replay(doc,a,None,raw,compiler_sha256="0"*64);self.assertEqual(r["status"],"UNKNOWN",r)
    def test_inconclusive_replay_and_new_unknown_not_mismatch(self):
        a=self.source("identity","int f(int x){return x;}")
        raw=spec([None],bounds(0,1));doc=self.report("contract",a,None,raw)
        self.assertEqual(doc["status"],"UNSUPPORTED",doc)
        r=self.replay(doc,a,None,raw);self.assertEqual(r["status"],"MATCHED_INCONCLUSIVE",r)
        # Recomputed UNKNOWN with verified compiler admission is not a
        # conclusive mismatch, even if an old receipt claimed VERIFIED.
        goodraw=spec([bounds(0,1)],bounds(0,1));verified=self.report("contract",a,None,goodraw)
        with patch.object(s.conditional,"run_solver",side_effect=sentinel.Unknown("solver timeout")):
            r=self.replay(verified,a,None,goodraw)
        self.assertEqual(r["status"],"UNKNOWN",r)
        self.assertEqual(r["requested_statuses"],{"L3":"UNKNOWN"})
    def test_actual_cli_recheck_exit_codes(self):
        a=self.source("identity","int f(int x){return x;}")
        raw=spec([bounds(0,1)],bounds(0,1));doc=self.report("contract",a,None,raw)
        path=self.receipt(doc);spec_path=self.specfile(raw)
        cmd=[sys.executable,str(Path(s.__file__).resolve()),str(path),str(a),"--mode","conditional-contract",
             "--spec",str(spec_path),"--compiler",VM,"--compiler-sha256",self.pin,"--function","f","--z3-library",Z3,"--timeout-ms","5000"]
        p=subprocess.run(cmd,capture_output=True,check=False);self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)["status"],"MATCHED")
        path.write_text(json.dumps(dict(doc,status="FAILED")));p=subprocess.run(cmd,capture_output=True,check=False)
        self.assertEqual(p.returncode,3,p.stderr);self.assertEqual(json.loads(p.stdout)["status"],"MISMATCH")

if __name__=="__main__":unittest.main()
