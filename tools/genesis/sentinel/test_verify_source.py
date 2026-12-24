import base64
import hashlib
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

import sentinel
import verify_source as s

FIXTURE=Path(__file__).parent/'fixtures'


class Replay(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        d=Path(self.temp.name)
        self.source=d/'main.dur'
        self.ir=d/'main.durir'
        self.obj=d/'main.o'
        self.compiler=d/'dur-genesis'
        self.source.write_bytes((FIXTURE/'checked-neg-mul.dur').read_bytes())
        self.ir.write_bytes((FIXTURE/'checked-neg-mul.durir').read_bytes())
        self.obj.write_bytes(base64.b64decode((FIXTURE/'checked-neg-mul.macho.b64').read_bytes()))
    def mock_compiler(self,body):
        self.compiler.write_text("#!"+sys_executable()+"\n"+body)
        self.compiler.chmod(0o700)
    def test_hash_binding_and_no_overwrite(self):
        expected=self.ir.read_bytes()
        self.mock_compiler("import sys\nsys.stdout.buffer.write("+repr(expected)+")\n")
        before=[p.read_bytes() for p in (self.source,self.ir,self.obj,self.compiler)]
        r=s.replay(self.compiler,self.source,self.ir,self.obj,'negate')
        self.assertEqual((r["source_ir_match"],r["status"]),(True,"VERIFIED_LEAF"))
        for field,data in zip(("source_sha256","ir_sha256","object_sha256","compiler_sha256"),before):
            self.assertEqual(r[field],hashlib.sha256(data).hexdigest())
        self.assertEqual([p.read_bytes() for p in (self.source,self.ir,self.obj,self.compiler)],before)
    def test_ir_mismatch(self):
        expected=self.ir.read_bytes()
        self.mock_compiler("import sys\nsys.stdout.buffer.write("+repr(expected)+")\n")
        self.ir.write_bytes(expected.replace(b'const 42',b'const 43'))
        r=s.replay(self.compiler,self.source,self.ir,self.obj,'negate')
        self.assertEqual((r['status'],r['source_ir_match']),('SOURCE_IR_MISMATCH',False))
    def test_bad_path_compiler_failure_timeout_and_stdout_cap(self):
        r=s.replay(self.compiler,self.source,self.ir,self.obj,'negate')
        self.assertEqual(r['status'],'UNVERIFIED')
        for script,error in [('raise SystemExit(4)','exit 4'),
                             ('import time; time.sleep(2)','timed out'),
                             ('import sys; sys.stdout.buffer.write(b"x"*300000)','exceeds IR limit')]:
            self.mock_compiler(script)
            with patch.object(s,'TIMEOUT',0.3):
                r=s.replay(self.compiler,self.source,self.ir,self.obj,'negate')
            self.assertEqual(r['status'],'UNVERIFIED')
            self.assertIn(error,r['reason'])
    def test_actual_compiler_replay(self):
        value=os.environ.get('GENESIS_SENTINEL_DUR')
        if not value:
            self.skipTest("set GENESIS_SENTINEL_DUR to native dur-genesis executable path")
        compiler=Path(value)
        for name in ('negate','product'):
            r=s.replay(compiler,self.source,self.ir,self.obj,name)
            self.assertEqual((r["source_ir_match"],r["status"]),(True,"VERIFIED_LEAF"),r)
        original=self.source.read_bytes()
        self.source.write_bytes(original.replace(b'return -a',b'return a '))
        r=s.replay(compiler,self.source,self.ir,self.obj,'negate')
        self.assertEqual(r['status'],'SOURCE_IR_MISMATCH')
        self.source.write_bytes(original)
        self.ir.write_bytes(self.ir.read_bytes().replace(b'const 42',b'const 43'))
        r=s.replay(compiler,self.source,self.ir,self.obj,'negate')
        self.assertEqual(r['status'],'SOURCE_IR_MISMATCH')


def sys_executable():
    import sys
    return sys.executable

class ConditionalReplay(unittest.TestCase):
    def test_selected_ir3_actual_compiler(self):
        value=os.environ.get('GENESIS_SENTINEL_DUR')
        if not value:
            self.skipTest("set GENESIS_SENTINEL_DUR to native dur-genesis executable path with IR3")
        with tempfile.TemporaryDirectory() as d:
            obj=Path(d)/'select.o'
            obj.write_bytes(base64.b64decode((FIXTURE/'select.macho.b64').read_bytes()))
            for name in ('equal','less','minval','maxval'):
                r=s.replay(Path(value),FIXTURE/'select.dur',FIXTURE/'select.durir',obj,name)
                self.assertEqual((r["source_ir_match"],r["status"]),(True,"VERIFIED_LEAF"),r)
