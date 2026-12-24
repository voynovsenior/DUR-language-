import base64
import struct
import unittest
from pathlib import Path
import sentinel as s

OBJ=base64.b64decode((Path(__file__).parent/"fixtures/llvm19-macos-arm64.o.b64").read_bytes())
IR=b"DURIR 1 i64-checked\nfn answer 10 12\nconst 42\nend\nfn identity 22 23 x\narg 0\nend\nfn main 30 31\nconst 0\nend\n"
def words(*w):
    return struct.pack("<%dI"%len(w),*w)
def replace(name,offset,w):
    _,base=s.function_bytes(OBJ,name)
    a=bytearray(OBJ)
    a[base+offset:base+offset+4]=words(w)
    return bytes(a)
class Sentinel(unittest.TestCase):
    def test_real_llvm_apple_object(self):
        for name,size in [('identity',16),('answer',20)]:
            r=s.check(IR,OBJ,name,b' '*24)
            self.assertEqual((r["status"],r["checked_bytes"]),("VERIFIED_LEAF",size))
            self.assertEqual(len(r["source_sha256"]),64)
    def test_store_wrong_argument(self):
        bad=replace('identity',8,0xf900003f) # str xzr,[x1]
        r=s.check(IR,bad,'identity')
        self.assertEqual((r['status'],r['instruction_offset']),('UNVERIFIED',8))
        self.assertNotEqual(r['object_sha256'],s.check(IR,OBJ,'identity')['object_sha256'])
    def test_change_literal(self):
        bad=replace('answer',4,0x52800569) # mov w9,#43
        self.assertEqual(s.check(IR,bad,'answer')['status'],'UNVERIFIED')
    def test_store_wrong_address(self):
        bad=replace('identity',8,0xf9000428)
        self.assertEqual(s.check(IR,bad,'identity')['instruction_offset'],8)
    def test_missing_status(self):
        bad=replace('identity',4,0x52800020)
        self.assertEqual(s.check(IR,bad,'identity')['status'],'UNVERIFIED')
    def test_reject_unsupported_instructions(self):
        for w in [0x14000000,0xd63f0100,0x91000400,0xd4200000,0xda000000,0xffffffff,0xd65f0100]:
            r=s.check(IR,replace('identity',0,w),'identity')
            self.assertEqual((r['status'],r.get('instruction_offset')),('UNVERIFIED',0))
    def test_callee_saved_write_not_accepted(self):
        self.assertEqual(s.check(IR,replace('identity',0,0xaa0003f3),'identity')['status'],'UNVERIFIED')
    def test_return_without_output(self):
        self.assertEqual(s.check(IR,replace('identity',0,0xd65f03c0),'identity')['status'],'UNVERIFIED')
    def test_missing_return(self):
        self.assertEqual(s.check(IR,replace('identity',12,0x2a1f03e0),'identity')['status'],'UNVERIFIED')
    def test_unsupported_ir(self):
        for bad in [IR.replace(b'const 42',b'const 42\nconst 1\nadd'),IR.replace(b'arg 0',b'arg 1'),
                    IR.replace(b'const 42',b'const 9223372036854775808'),IR.replace(b'const 42',b'arg 0'),
                    IR.replace(b'fn answer',b'fn missing'),IR.replace(b'DURIR 1',b'DURIR 2')]:
            name='identity' if b'arg 1' in bad else 'answer'
            self.assertEqual(s.check(bad,OBJ,name)['status'],'UNVERIFIED')
    def test_unknown_object(self):
        for n in range(len(OBJ)):
            self.assertEqual(s.check(IR,OBJ[:n],'identity')['status'],'UNVERIFIED')
        bad=bytearray(OBJ); bad[4]=7
        self.assertEqual(s.check(IR,bad,'identity')['status'],'UNVERIFIED')
    def test_section_relocation(self):
        bad=bytearray(OBJ); i=bad.index(b'__text\0'); struct.pack_into('<I',bad,i+60,1)
        self.assertEqual(s.check(IR,bad,'identity')['status'],'UNVERIFIED')
    def test_source_hash_not_semantic_proof(self):
        a,b=[s.check(IR,OBJ,'answer',x*40) for x in [b'a',b'b']]
        self.assertNotEqual(a['source_sha256'],b['source_sha256'])
        self.assertEqual(a['status'],b['status'])
    def test_negative_and_large_constant(self):
        for n,wordseq in [(-1,[0x92800008]),(0x12340020,[0xd2800408,0xf2a24688])]:
            self.assertGreater(s.verify(words(0xaa0003e9,*wordseq,0xf9000128,0x2a1f03e0,0xd65f03c0),0,('const',n&s.MASK)),0)
    def test_pinned_compiler_output(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'profile.durir').read_bytes()
        src=(d/'profile.dur').read_bytes()
        obj=base64.b64decode((d/'profile.macho.b64').read_bytes())
        for name,status in [('main','VERIFIED_LEAF'),('identity','VERIFIED_LEAF'),('cube','UNVERIFIED')]:
            self.assertEqual(s.check(ir,obj,name,src)['status'],status)
    def test_malformed_wire(self):
        for bad in [IR.rstrip(),IR+b'garbage\n',IR.replace(b'arg 0',b'arg 00'),
                    IR.replace(b'fn main',b'fn nope'),IR.replace(b'fn main',b'fn answer'),
                    IR.replace(b'const 0\nend',b'const 0\nadd\nend')]:
            self.assertEqual(s.check(bad,OBJ,'identity')['status'],'UNVERIFIED')
    def test_api_caps(self):
        for ir,obj,src in [(bytes(s.MAX_IR+1),OBJ,None),(IR,bytes(s.MAX_OBJECT+1),None),(IR,OBJ,bytes(s.MAX_SOURCE+1))]:
            r=s.check(ir,obj,'identity',src)
            self.assertEqual(r['status'],'UNVERIFIED')
            self.assertIn('exceeds size limit',r['reason'])
            self.assertNotIn('object_sha256',r)
    def test_metadata_caps(self):
        bad=bytearray(OBJ)
        struct.pack_into('<I',bad,16,s.MAX_COMMANDS+1)
        self.assertIn('metadata exceeds',s.check(IR,bad,'identity')['reason'])
        bad=bytearray(OBJ)
        pos=32
        while struct.unpack_from('<I',bad,pos)[0]!=2:
            pos+=struct.unpack_from('<I',bad,pos+4)[0]
        struct.pack_into('<I',bad,pos+12,s.MAX_SYMBOLS+1)
        self.assertIn('symbol count',s.check(IR,bad,'identity')['reason'])
    def test_bounded_file_reads(self):
        import tempfile
        import os
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); ir=base/'input'; obj=base/'object'; src=base/'source'
            ir.write_bytes(IR); obj.write_bytes(OBJ)
            self.assertEqual(s.check_files(ir,obj,'identity')['status'],'VERIFIED_LEAF')
            self.assertEqual(s.check_files(ir,base/'missing','identity')['status'],'UNVERIFIED')
            self.assertEqual(s.check_files(ir,base,'identity')['status'],'UNVERIFIED')
            with obj.open('wb') as f: f.truncate(s.MAX_OBJECT+1)
            self.assertIn('size limit',s.check_files(ir,obj,'identity')['reason'])
            obj.write_bytes(OBJ)
            with src.open('wb') as f: f.truncate(s.MAX_SOURCE+1)
            self.assertIn('source exceeds',s.check_files(ir,obj,'identity',src)['reason'])
            if hasattr(os,'mkfifo'):
                fifo=base/'fifo'; os.mkfifo(fifo)
                self.assertIn('regular file',s.check_files(ir,fifo,'identity')['reason'])
    def test_checked_arithmetic_real_llvm(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked32.durir').read_bytes()
        src=(d/'checked32.dur').read_bytes()
        obj=base64.b64decode((d/'checked32.macho.b64').read_bytes())
        for name in ('add','sub'):
            r=s.check(ir,obj,name,src)
            self.assertEqual((r['status'],r.get('checked_bytes'),r.get('proof_kind')),
                             ('VERIFIED_LEAF',28,'checked-'+name))
            self.assertEqual(r['object_sha256'],'a99ca622f43d16bafd067265d76a0ad5a17715d31b7944befe9d318dafb733d4')
    def test_checked_arithmetic_every_instruction_bit(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked32.durir').read_bytes()
        obj=base64.b64decode((d/'checked32.macho.b64').read_bytes())
        for name in ('add','sub'):
            _,base=s.function_bytes(obj,name)
            for bit in range(28*8):
                bad=bytearray(obj)
                bad[base+bit//8]^=1<<(bit%8)
                r=s.check(ir,bad,name)
                self.assertEqual((r['status'],r.get('instruction_offset')),
                                 ('UNVERIFIED',bit//32*4))
    def test_checked_arithmetic_changed_source_ops_and_ir2(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked32.durir').read_bytes()
        obj=base64.b64decode((d/'checked32.macho.b64').read_bytes())
        for bad in (ir.replace(b'\nadd\n',b'\nsub\n'),
                    ir.replace(b'arg 0\narg 1\nadd',b'arg 1\narg 0\nadd'),
                    ir.replace(b'DURIR 1',b'DURIR 2')):
            self.assertEqual(s.check(bad,obj,'add')['status'],'UNVERIFIED')
    def test_checked_arithmetic_truncated_path(self):
        code=words(0xab010008,0x54000067,0x52800020,0xd65f03c0,
                   0x2a1f03e0,0xf9000048,0xd65f03c0)
        for size in range(len(code)):
            with self.assertRaises(s.Unknown):
                s.verify(code[:size],2,('add',0,1))
    def test_neg_mul_checked_arithmetic_real_llvm(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked-neg-mul.durir').read_bytes()
        src=(d/'checked-neg-mul.dur').read_bytes()
        obj=base64.b64decode((d/'checked-neg-mul.macho.b64').read_bytes())
        for name,size,kind in (('negate',28,'neg'),('product',36,'mul')):
            r=s.check(ir,obj,name,src)
            self.assertEqual((r['status'],r.get('checked_bytes'),r.get('proof_kind')),
                             ('VERIFIED_LEAF',size,'checked-'+kind))
            self.assertEqual(r['object_sha256'],'2384d6040d11d405d8f5d6cf4c328bc96e4ac6ffcc4a323cc3b2219097706000')
    def test_neg_mul_every_instruction_bit(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked-neg-mul.durir').read_bytes()
        obj=base64.b64decode((d/'checked-neg-mul.macho.b64').read_bytes())
        for name,size in (('negate',28),('product',36)):
            _,base=s.function_bytes(obj,name)
            for bit in range(size*8):
                bad=bytearray(obj)
                bad[base+bit//8]^=1<<(bit%8)
                r=s.check(ir,bad,name)
                self.assertEqual((r['status'],r.get('instruction_offset')),
                                 ('UNVERIFIED',bit//32*4))
    def test_neg_mul_changed_ir_and_ir3(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'checked-neg-mul.durir').read_bytes()
        obj=base64.b64decode((d/'checked-neg-mul.macho.b64').read_bytes())
        for bad,name in ((ir.replace(b'\nneg\n',b'\nneg\nneg\n'),'negate'),
                         (ir.replace(b'\nmul\n',b'\nsub\n'),'product'),
                         (ir.replace(b'DURIR 1',b'DURIR 3'),'negate')):
            self.assertEqual(s.check(bad,obj,name)['status'],'UNVERIFIED')
    def test_neg_mul_truncated_paths(self):
        d=Path(__file__).parent/'fixtures'
        obj=base64.b64decode((d/'checked-neg-mul.macho.b64').read_bytes())
        for name,count,expr,size in (('negate',1,('neg',0),28),('product',2,('mul',0,1),36)):
            code,_=s.function_bytes(obj,name)
            for n in range(size):
                with self.assertRaises(s.Unknown):
                    s.verify(code[:n],count,expr)
    def test_select_real_llvm(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'select.durir').read_bytes()
        src=(d/'select.dur').read_bytes()
        obj=base64.b64decode((d/'select.macho.b64').read_bytes())
        for name,kind in (('minval','select-args-lt'),('maxval','select-args-gt'),
                          ('less','select-bool-lt'),('equal','select-bool-eq')):
            r=s.check(ir,obj,name,src)
            self.assertEqual((r["status"],r.get("proof_kind"),r.get("checked_bytes")),
                             ("VERIFIED_LEAF",kind,20))
            self.assertEqual(r["object_sha256"],"94d7d6f8334162951886a27feec417857309ceaa172dc381648bae2ca1488f48")
        self.assertEqual(s.check(ir,obj,'main')['status'],'UNVERIFIED')
    def test_select_every_instruction_bit(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'select.durir').read_bytes()
        obj=base64.b64decode((d/'select.macho.b64').read_bytes())
        for name in ('equal','less','minval','maxval'):
            _,off=s.function_bytes(obj,name)
            for bit in range(20*8):
                bad=bytearray(obj)
                bad[off+bit//8]^=1<<(bit%8)
                r=s.check(ir,bad,name)
                self.assertEqual((r["status"],r.get("instruction_offset")),
                                 ("UNVERIFIED",bit//32*4))
    def test_select_unsupported_ir_and_truncated_body(self):
        d=Path(__file__).parent/'fixtures'
        ir=(d/'select.durir').read_bytes()
        obj=base64.b64decode((d/'select.macho.b64').read_bytes())
        for bad in (ir.replace(b'brfalse 6',b'brfalse 5'),
                    ir.replace(b'\nlt\n',b'\nle\n'),
                    ir.replace(b'arg 0\narg 1\n',b'arg 1\narg 0\n'),
                    ir.replace(b'arg 0\nret\narg 1\nret',b'arg 1\nret\narg 0\nret'),
                    ir.replace(b'\neq\n',b'\nne\n'),
                    ir.replace(b'DURIR 3',b'DURIR 4')):
            self.assertEqual(s.check(bad,obj,'minval')["status"],"UNVERIFIED")
        for name in ('equal','less','minval','maxval'):
            code,_=s.function_bytes(obj,name)
            n,expr,_=s.target(ir,name)
            for k in range(20):
                with self.assertRaises(s.Unknown):
                    s.verify(code[:k],n,expr)
