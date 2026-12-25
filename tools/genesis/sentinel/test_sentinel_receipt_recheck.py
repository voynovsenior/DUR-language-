import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sentinel_receipt_recheck as s

VM=os.getenv("GENESIS_SENTINEL_DUR");Z3=os.getenv("GENESIS_SENTINEL_Z3_LIBRARY")
F=Path(os.getenv("GENESIS_SENTINEL_REPORT_FIXTURES",str(Path(__file__).parent/"fixtures")))
class Boundary(unittest.TestCase):
    def test_strict_json(self):
        for raw in (b'null',b'[]',b'{}',b'{"profile":"dur3-sentinel-typed-report-v1","certified":false,"certificate":null,"certificate":null}',
                    b'{"profile":"dur3-sentinel-typed-report-v1","certified":0,"certificate":null}',
                    b'{"profile":"dur3-sentinel-typed-report-v1","certified":true,"certificate":"proof"}',
                    b'{"profile":"dur3-sentinel-typed-report-v1","certified":false,"certificate":null,"v":NaN}',
                    b'{"profile":"dur3-sentinel-typed-report-v1","certified":false,"certificate":null,"v":1e999}',
                    b" "* (s.MAX_RECEIPT+1)):
            with self.subTest(raw=raw[:90]),self.assertRaises((s.sentinel.Unknown,ValueError)):
                s.parse_receipt(raw)
    def test_mode_never_comes_from_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"r.json"
            p.write_text(json.dumps({"profile":s.l4.PROFILE,"certified":False,"certificate":None}))
            with patch.object(s.typed,"inspect_report",side_effect=AssertionError("no run")):
                r=s.recheck(p,Path(td)/"not-needed",mode="typed")
            self.assertEqual(r["status"],"UNKNOWN")

@unittest.skipUnless(VM,"actual compiler required")
class Native(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.pin=hashlib.sha256(Path(VM).read_bytes()).hexdigest()
    def tearDown(self): self.temp.cleanup()
    def write(self,doc):
        p=self.root/"receipt.json";p.write_text(json.dumps(doc,indent=2));return p
    def machine(self):
        inp=F/"typed-cmp.durir";o=self.root/"cmp.o";o.write_bytes(base64.b64decode((F/"typed-cmp.elf.b64").read_bytes()))
        opts=dict(compiler=Path(VM),compiler_sha256=self.pin,function="eqv",machine_profile="x86-i64-compare",object_path=o)
        r=s.typed.inspect_report(inp,**opts);self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
        return inp,o,opts,r
    def test_real_receipt_and_tamper(self):
        inp,o,opts,receipt=self.machine()
        r=s.recheck(self.write(receipt),inp,mode="typed",**opts)
        self.assertEqual(r["status"],"MATCHED");self.assertFalse(r["certified"])
        self.assertEqual(r["requested_statuses"]["L5"],"VERIFIED")
        for key,bad in (("object_sha256","0"*64),("input_sha256","0"*64),("compiler_sha256","0"*64),("function","other"),("future_key","injection")):
            r=s.recheck(self.write(dict(receipt,**{key:bad})),inp,mode="typed",**opts)
            self.assertEqual(r["status"],"MISMATCH",r)
        m=bytearray(o.read_bytes());m[receipt["levels"]["L5"]["receipt"]["object_offset"]]^=1;o.write_bytes(m)
        r=s.recheck(self.write(receipt),inp,mode="typed",**opts)
        self.assertEqual(r["status"],"MISMATCH");self.assertEqual(r["requested_statuses"]["L5"],"FAILED")
    def test_wrong_compiler_pin_and_unknown_report(self):
        inp,o,opts,receipt=self.machine()
        r=s.recheck(self.write(receipt),inp,mode="typed",**dict(opts,compiler_sha256="0"*64))
        self.assertEqual(r["status"],"UNKNOWN")
        untrusted=s.typed.inspect_report(inp,**dict(opts,object_path=None))
        self.assertEqual(untrusted["levels"]["L5"]["status"],"UNKNOWN")
        r=s.recheck(self.write(untrusted),inp,mode="typed",**dict(opts,object_path=None))
        self.assertEqual(r["status"],"MATCHED_INCONCLUSIVE")
    def test_untrusted_receipt_paths_not_executed(self):
        inp,o,opts,receipt=self.machine()
        marker=self.root/"unexpected";fake=self.root/"tool"
        fake.write_text("#!/bin/sh\ntouch '"+str(marker)+"'\n");fake.chmod(0o700)
        forged=dict(receipt,compiler=str(fake),after=str(fake),object_path=str(fake))
        r=s.recheck(self.write(forged),inp,mode="typed",**opts)
        self.assertEqual(r["status"],"MISMATCH");self.assertFalse(marker.exists())

@unittest.skipUnless(VM and Z3,"actual compiler and solver required")
class L4(unittest.TestCase):
    def test_actual_unsat_sat_and_tampered_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);a=p/"a.dur";b=p/"b.dur";c=p/"c.dur";receipt=p/"r.json"
            sig="int f(int x,int y,bool enabled)"
            for path,body in ((a,"if(enabled){return x;}else{return y;}"),(b,"if(!enabled){return y;}else{return x;}"),(c,"if(enabled){return y;}else{return x;}")):
                path.write_text(sig+"{"+body+"}\nint main(){return 0;}\n")
            opts=dict(compiler=Path(VM),compiler_sha256=hashlib.sha256(Path(VM).read_bytes()).hexdigest(),function="f",l4_profile="terminal-tree",z3_library=Path(Z3),timeout=5000)
            for other,status in ((b,"VERIFIED"),(c,"FAILED")):
                r=s.l4.inspect_report(a,other,**opts);self.assertEqual(r["levels"]["L4"]["status"],status,r)
                receipt.write_text(json.dumps(r))
                replay=s.recheck(receipt,a,mode="l4",after=other,**opts)
                self.assertEqual(replay["status"],"MATCHED",replay);self.assertEqual(replay["requested_statuses"]["L4"],status)
                self.assertFalse(replay["certified"])
                wrong=s.recheck(receipt,a,mode="l4",after=other,**dict(opts,z3_library=p/"missing"))
                self.assertEqual(wrong["status"],"UNKNOWN")
                r["levels"]["L4"]["receipt"]["query_sha256"]="0"*64;receipt.write_text(json.dumps(r))
                self.assertEqual(s.recheck(receipt,a,mode="l4",after=other,**opts)["status"],"MISMATCH")
