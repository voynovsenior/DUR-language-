import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sentinel_typed_report as s

F=Path(os.getenv("GENESIS_SENTINEL_REPORT_FIXTURES",str(Path(__file__).parent/"fixtures")))
VM=os.getenv("GENESIS_SENTINEL_DUR")
MACHINES=(
    ("typed-cmp.dur", "typed-cmp.durir","typed-cmp.elf.b64","eqv","x86-i64-compare"),
    ("typed-cmp.dur", "typed-cmp.durir","typed-cmp-arm64.macho.b64","eqv","arm64-i64-compare"),
    ("typed-bool-abi.dur", "typed-bool-abi.durir","typed-bool-abi.elf.b64","eqv","x86-bool-abi"),
    ("typed-bool-abi.dur", "typed-bool-abi.durir","typed-bool-abi-arm64.macho.b64","eqv","arm64-bool-abi"),
)
class Boundary(unittest.TestCase):
    def test_bad_envelope_is_refused(self):
        v={"profile":"genesis-typed-shield-v1","scope":"admitted pure typed scalar IR; not OS isolation",
           "function":"eqv","effects":[],"capabilities":[],"max_fuel":4,"max_call_depth":1,
           "max_frame_stack":2,"max_frame_locals":0,"budget":10}
        self.assertEqual(s.validate_shield(json.dumps(v),"eqv",10),v)
        for k,bad in (("effects",["network"]),("max_fuel",True),("max_fuel",11),
                      ("max_call_depth",0),("max_frame_stack",-1),("budget",True),("function","other"),("scope","certified"),("capabilities",None)):
            with self.subTest(k=k,bad=bad),self.assertRaises(s.sentinel.Unknown):
                s.validate_shield(json.dumps(dict(v,**{k:bad})),"eqv",10)
    def test_unknown_when_no_authority(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.dur";p.write_text("int main(){return 0;}")
            with patch.object(s,"run_tool",side_effect=AssertionError("must not execute")):
                r=s.inspect_report(p)
            self.assertEqual(r["levels"]["L1"]["status"],"UNKNOWN")
            self.assertFalse(r["certified"])

@unittest.skipUnless(VM,"actual compiler required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self): self.temp.cleanup()
    def fixtures(self,idx=0):
        src,ir,encoded,fn,profile=MACHINES[idx];obj=self.root/"artifact.o"
        obj.write_bytes(base64.b64decode((F/encoded).read_bytes()))
        return F/src,F/ir,obj,fn,profile
    def call(self,path,obj,fn,profile,**extra):
        return s.inspect_report(path,**dict(compiler=Path(VM),compiler_sha256=self.pin,function=fn,
             object_path=obj,machine_profile=profile,**extra))
    def certified_never(self,r):
        self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
        for n in ("L2","L3","L4"):self.assertEqual(r["levels"][n]["status"],"UNSUPPORTED")
    def test_all_four_actual_profiles_source_and_ir(self):
        for i in range(len(MACHINES)):
            src,ir,obj,fn,profile=self.fixtures(i)
            for path in (src,ir):
                r=self.call(path,obj,fn,profile)
                self.certified_never(r)
                for n in ("L1","L5"): self.assertEqual(r["levels"][n]["status"],"VERIFIED",r)
                self.assertEqual(r["shield"]["status"],"VERIFIED",r)
                self.assertEqual(r["input_sha256"],hashlib.sha256(path.read_bytes()).hexdigest())
                self.assertEqual(r["ir_sha256"],hashlib.sha256(ir.read_bytes()).hexdigest())
                self.assertEqual(r["levels"]["L5"]["receipt"]["object_sha256"],hashlib.sha256(obj.read_bytes()).hexdigest())
    def test_pin_mismatch_no_execution(self):
        _,ir,obj,fn,profile=self.fixtures()
        with patch.object(s,"run_tool",side_effect=AssertionError("must not execute")):
            r=s.inspect_report(ir,compiler=Path(VM),compiler_sha256="0"*64,function=fn,object_path=obj,machine_profile=profile)
            self.assertIn("pin mismatch",r["reason"]);self.assertEqual(r["levels"]["L1"]["status"],"UNKNOWN")
            r=s.inspect_report(ir,compiler=self.root/"missing",compiler_sha256=self.pin,function=fn,object_path=obj,machine_profile=profile)
            self.assertIn("unavailable",r["reason"]);self.assertEqual(r["shield"]["status"],"UNKNOWN")
    def test_machine_failure_shield_distinction(self):
        _,ir,obj,fn,profile=self.fixtures()
        m=bytearray(obj.read_bytes());m[64]^=1;obj.write_bytes(m)
        r=self.call(ir,obj,fn,profile);self.certified_never(r)
        self.assertEqual(r["levels"]["L5"]["status"],"FAILED");self.assertEqual(r["levels"]["L1"]["status"],"VERIFIED")
        self.assertEqual(r["shield"]["status"],"VERIFIED")
        r=self.call(ir,obj,fn,profile,budget=1);self.assertEqual(r["shield"]["status"],"FAILED")
    def test_unsupported_and_unknown_not_failed(self):
        _,ir,obj,fn,profile=self.fixtures()
        r=self.call(ir,obj,fn,"future-llvm-magic");self.assertEqual(r["levels"]["L5"]["status"],"UNSUPPORTED")
        r=self.call(ir,obj,fn,"x86-bool-abi");self.assertEqual(r["levels"]["L5"]["status"],"UNSUPPORTED")
        r=self.call(ir,None,fn,profile);self.assertEqual(r["levels"]["L5"]["status"],"UNKNOWN")
        r=self.call(ir,self.root/"missing",fn,profile)
        self.assertEqual(r["levels"]["L5"]["status"],"UNKNOWN")
        self.assertEqual(r["levels"]["L1"]["status"],"VERIFIED");self.assertEqual(r["shield"]["status"],"VERIFIED")
        with patch.object(s.importlib,"import_module",side_effect=ModuleNotFoundError("unavailable")):
            r=self.call(ir,obj,fn,profile)
            self.assertEqual(r["levels"]["L5"]["status"],"UNKNOWN")
    def test_invalid_source_rejected_and_object_never_executed(self):
        _,_,obj,fn,profile=self.fixtures();bad=self.root/"bad.dur";bad.write_text("int main(){ return true; }")
        r=self.call(bad,obj,fn,profile)
        self.assertEqual(r["levels"]["L1"]["status"],"FAILED");self.assertEqual(r["levels"]["L5"]["status"],"UNKNOWN")
        _,ir,obj,fn,profile=self.fixtures()
        marker=self.root/"must-not-exist"
        obj.write_text("#!/bin/sh\ntouch '"+str(marker)+"'\n");obj.chmod(0o700)
        r=self.call(ir,obj,fn,profile);self.assertEqual(r["levels"]["L5"]["status"],"FAILED");self.assertFalse(marker.exists())
    def test_bad_machine_receipt_cannot_verify(self):
        _,ir,obj,fn,profile=self.fixtures()
        module=s.importlib.import_module(s.PROFILES[profile])
        with patch.object(module,"check",return_value={"status":"VERIFIED_LEAF","profile":module.PROFILE,"ir_sha256":"0"*64,"object_sha256":"0"*64,"checked_bytes":1}):
            r=self.call(ir,obj,fn,profile)
        self.assertEqual(r["levels"]["L5"]["status"],"UNKNOWN")
