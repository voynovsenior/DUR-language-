import base64
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sentinel
import verify_source
import verify_module

FIX=Path(__file__).parent/'fixtures'


class ModuleReplay(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.compiler=self.root/'compiler'
        self.compiler.write_bytes(b'fake compiler')
        self.compiler.chmod(0o700)
    def inputs(self,fixture):
        source=FIX/(fixture+'.dur')
        ir=FIX/(fixture+'.durir')
        obj=self.root/'fixture.o'
        obj.write_bytes(base64.b64decode((FIX/(fixture+'.macho.b64')).read_bytes()))
        return source,ir,obj
    def test_exact_once_all_pass(self):
        source,ir,obj=self.inputs('all-leaves')
        with patch.object(verify_source,'lower_snapshot',return_value=ir.read_bytes()) as replay:
            r=verify_module.verify_module(self.compiler,source,ir,obj)
        replay.assert_called_once_with(self.compiler.read_bytes(),source.read_bytes())
        self.assertEqual((r["status"],r["counts"]),("ALL_LEAVES_VERIFIED",{"total":6,"verified":6,"unverified":0}))
        self.assertEqual(r["object_sha256"],"bb89a1aa8a0ace7d58ecc23b4a1e54e7ceec1eb8fcad4f5b0d74b9db44a18bd6")
        self.assertEqual(sorted(f['proof_kind'] for f in r["functions"]),
                         ['checked-add','checked-mul','checked-neg','checked-sub','copy-or-constant','copy-or-constant'])
    def test_mixed_and_machine_mutation(self):
        source,ir,obj=self.inputs('profile')
        with patch.object(verify_source,'lower_snapshot',return_value=ir.read_bytes()):
            r=verify_module.verify_module(self.compiler,source,ir,obj)
        self.assertEqual((r["status"],r["counts"]),("UNVERIFIED",{"total":3,"verified":2,"unverified":1}))
        source,ir,obj=self.inputs('all-leaves')
        b=bytearray(obj.read_bytes())
        _,off=sentinel.function_bytes(b,'product')
        b[off+12]^=1
        obj.write_bytes(b)
        with patch.object(verify_source,'lower_snapshot',return_value=ir.read_bytes()):
            r=verify_module.verify_module(self.compiler,source,ir,obj)
        self.assertEqual((r["status"],r["counts"]),("UNVERIFIED",{"total":6,"verified":5,"unverified":1}))
        self.assertEqual(next(f for f in r["functions"] if f["symbol"]=="_dur3_product")["instruction_offset"],12)
    def test_mismatch_and_ir2_ir3(self):
        source,ir,obj=self.inputs('all-leaves')
        with patch.object(verify_source,'lower_snapshot',return_value=b'wrong'):
            r=verify_module.verify_module(self.compiler,source,ir,obj)
        self.assertEqual(r["status"],"SOURCE_IR_MISMATCH")
        for version in (b'2',b'3',b'4'):
            path=self.root/'module.durir'
            path.write_bytes(ir.read_bytes().replace(b'DURIR 1',b'DURIR '+version))
            with patch.object(verify_source,'lower_snapshot',return_value=path.read_bytes()):
                r=verify_module.verify_module(self.compiler,source,path,obj)
            self.assertEqual((r["status"],r["functions"],r["source_ir_match"]),("UNVERIFIED",[],True))
    def test_real_compiler(self):
        path=os.environ.get('GENESIS_SENTINEL_DUR')
        if not path:
            self.skipTest("set GENESIS_SENTINEL_DUR for genuine compiler replay")
        source,ir,obj=self.inputs('all-leaves')
        r=verify_module.verify_module(Path(path),source,ir,obj)
        self.assertEqual(r["status"],"ALL_LEAVES_VERIFIED",r)
        changed=self.root/'changed.dur'
        changed.write_bytes(source.read_bytes().replace(b'return a+b',b'return a-b'))
        r=verify_module.verify_module(Path(path),changed,ir,obj)
        self.assertEqual(r["status"],"SOURCE_IR_MISMATCH")
        source,ir,obj=self.inputs('profile')
        r=verify_module.verify_module(Path(path),source,ir,obj)
        self.assertEqual(r["counts"],{"total":3,"verified":2,"unverified":1},r)
