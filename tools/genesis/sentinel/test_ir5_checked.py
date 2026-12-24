"""Finite mutation controls for pinned LLVM 19 ARM64 checked div/rem patterns."""
import base64
import hashlib
import os
from pathlib import Path
import tempfile
import unittest

import sentinel
import verify_source
import verify_module

FIX = Path(__file__).parent / 'fixtures'
SOURCE = (FIX/'divrem.dur').read_bytes()
IR = (FIX/'divrem.durir').read_bytes()
OBJ = base64.b64decode((FIX/'divrem.macho.b64').read_bytes())
HASH = '454f5bfbe34553217e1cb5daf529169a1fe6ab9fba09ec9528854717a66edf3f'
LAYOUT = {'quotient': (328,48), 'remainder': (376,52)}


def changed(ir, before, after):
    if before not in ir:
        raise ValueError('mutation did not apply')
    return ir.replace(before,after,1)


class CheckedDivRem(unittest.TestCase):
    def assert_rejected(self,result):
        self.assertEqual(result['status'],'UNVERIFIED',result)
        self.assertNotIn('proof_kind',result)
        self.assertNotIn('checked_bytes',result)

    def test_pinned_direct_leaves(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,size) in LAYOUT.items():
            code,base=sentinel.function_bytes(OBJ,name)
            self.assertEqual((base,len(code)),(offset,size))
            result=sentinel.check(IR,OBJ,name,SOURCE)
            self.assertEqual((result['status'],result['object_offset'],result['checked_bytes']),
                             ('VERIFIED_LEAF',offset,size),result)
            self.assertEqual(result['proof_kind'],'checked-div' if name=='quotient' else 'checked-rem')
            self.assertEqual(result['object_sha256'],HASH)
            self.assertEqual(result['ir_sha256'],hashlib.sha256(IR).hexdigest())
            self.assertEqual(result['source_sha256'],hashlib.sha256(SOURCE).hexdigest())

    def test_each_single_bit_in_all_checked_instructions(self):
        count=0
        for name,(offset,size) in LAYOUT.items():
            for byte in range(offset,offset+size):
                for bit in range(8):
                    mutant=bytearray(OBJ)
                    mutant[byte] ^= 1 << bit
                    with self.subTest(name=name,offset=byte-offset,bit=bit):
                        self.assert_rejected(sentinel.check(IR,mutant,name,SOURCE))
                    count+=1
        self.assertEqual(count,800)

    def test_each_truncated_object_prefix(self):
        count=0
        for name in LAYOUT:
            for n in range(len(OBJ)):
                with self.subTest(name=name,length=n):
                    self.assert_rejected(sentinel.check(IR,OBJ[:n],name))
                count+=1
        self.assertEqual(count,1104)

    def test_truncated_instruction_paths(self):
        count=0
        for name,(offset,size) in LAYOUT.items():
            argc,expected,_=sentinel.target(IR,name)
            self.assertEqual(argc,2)
            code=OBJ[offset:offset+size]
            for n in range(size):
                with self.subTest(name=name,length=n):
                    with self.assertRaises(sentinel.Unknown):
                        sentinel.verify(code[:n],argc,expected)
                count+=1
        self.assertEqual(count,100)

    def test_ir_operation_order_targets_and_nonleaves(self):
        for name,op,other in [('quotient',b'div',b'rem'),('remainder',b'rem',b'div')]:
            fragment=b'arg 0\narg 1\n'+op+b'\nend'
            for label,mutant in [
                ('swap operands',changed(IR,fragment,b'arg 1\narg 0\n'+op+b'\nend')),
                ('changed operation',changed(IR,fragment,b'arg 0\narg 1\n'+other+b'\nend')),
                ('constant nonleaf',changed(IR,fragment,b'const 84\nconst 2\n'+op+b'\nend')),
                ('extra computation',changed(IR,fragment,b'arg 0\narg 1\n'+op+b'\nconst 1\nadd\nend')),
                ('unknown arg',changed(IR,fragment,b'arg 0\narg 2\n'+op+b'\nend')),
                ('reverse functions',IR.replace(b'fn quotient',b'fn zquotient')),
                ('wrong header',IR.replace(b'DURIR 5',b'DURIR 4')),
                ('missing function',IR.replace(b'fn '+name.encode(),b'fn absent')),
                ('invalid IR terminator',IR[:-1]),
            ]:
                with self.subTest(name=name,case=label):
                    self.assert_rejected(sentinel.check(mutant,OBJ,name))
        self.assert_rejected(sentinel.check(IR,OBJ,'absent'))
        # Different function bytes and same-length instructions aren't enough:
        # metadata binds a symbol to its declared function and exact checked bytes.
        qoff,qsize=LAYOUT['quotient']
        roff,_=LAYOUT['remainder']
        bad=bytearray(OBJ)
        bad[qoff:qoff+qsize]=OBJ[roff:roff+qsize]
        self.assert_rejected(sentinel.check(IR,bad,'quotient'))

    @unittest.skipUnless(os.environ.get('GENESIS_SENTINEL_DUR'),'set GENESIS_SENTINEL_DUR for actual compiler replay')
    def test_real_source_replay_and_mismatch(self):
        compiler=Path(os.environ['GENESIS_SENTINEL_DUR']).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            src,ir,obj=(wd/n for n in ('divrem.dur','divrem.durir','divrem.o'))
            src.write_bytes(SOURCE)
            ir.write_bytes(IR)
            obj.write_bytes(OBJ)
            for name in LAYOUT:
                result=verify_source.replay(compiler,src,ir,obj,name)
                self.assertEqual((result['source_ir_match'],result['status']),
                                 (True,'VERIFIED_LEAF'),result)
                self.assertEqual(result['compiler_sha256'],hashlib.sha256(compiler.read_bytes()).hexdigest())
            aggregate=verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((aggregate['source_ir_match'],aggregate['status'],aggregate['functions']),
                             (True,'UNVERIFIED',[]),aggregate)
            self.assertEqual(aggregate['counts']['verified'],0)
            src.write_bytes(SOURCE.replace(b'return a / b;',b'return b / a;'))
            result=verify_source.replay(compiler,src,ir,obj,'quotient')
            self.assertEqual((result['source_ir_match'],result['status']),(False,'SOURCE_IR_MISMATCH'),result)
            self.assertEqual((ir.read_bytes(),obj.read_bytes()),(IR,OBJ))


if __name__=='__main__':
    unittest.main()
