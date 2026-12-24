"""Exact IR6 ARM64 leaf proof and finite rejection controls."""
import base64
import hashlib
import os
from pathlib import Path
import tempfile
import unittest

import sentinel
import verify_source
import verify_module

FIX=Path(__file__).parent/"fixtures"
SOURCE=(FIX/"bitwise.dur").read_bytes()
IR=(FIX/"bitwise.durir").read_bytes()
OBJ=base64.b64decode((FIX/"bitwise.macho.b64").read_bytes())
HASH="00b355c2a50e94af74498ed99b8239654c126d8ce0e65f3fb0dc0afd82a43a58"
LAYOUT={"and_bits":(392,"bitand"),"not_bits":(424,"bitnot"),
        "or_bits":(440,"bitor"),"xor_bits":(456,"bitxor")}


class BitwiseLeaves(unittest.TestCase):
    def assert_rejected(self,result):
        self.assertEqual(result["status"],"UNVERIFIED",result)
        self.assertNotIn("proof_kind",result)
        self.assertNotIn("checked_bytes",result)

    def test_exact_pinned_objects(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,op) in LAYOUT.items():
            code,base=sentinel.function_bytes(OBJ,name)
            self.assertEqual((base,len(code)),(offset,16))
            r=sentinel.check(IR,OBJ,name,SOURCE)
            self.assertEqual((r["profile"],r["status"],r["proof_kind"],
                              r["checked_bytes"],r["object_offset"]),
                             (sentinel.PROFILE_IR6,"VERIFIED_LEAF","total-"+op,16,offset),r)
            self.assertEqual(r["object_sha256"],HASH)
            self.assertEqual(r["ir_sha256"],hashlib.sha256(IR).hexdigest())
            self.assertEqual(r["source_sha256"],hashlib.sha256(SOURCE).hexdigest())

    def test_all_single_bit_instruction_mutations(self):
        count=0
        for name,(base,_) in LAYOUT.items():
            for byte in range(base,base+16):
                for bit in range(8):
                    mutant=bytearray(OBJ)
                    mutant[byte]^=1<<bit
                    self.assert_rejected(sentinel.check(IR,mutant,name))
                    count+=1
        self.assertEqual(count,512)

    def test_each_truncated_object_prefix(self):
        for name in LAYOUT:
            for n in range(len(OBJ)):
                self.assert_rejected(sentinel.check(IR,OBJ[:n],name))

    def test_truncated_or_extended_instruction_paths(self):
        for name in LAYOUT:
            argc,expected,_=sentinel.target(IR,name)
            code,_=sentinel.function_bytes(OBJ,name)
            for n in range(len(code)):
                with self.assertRaises(sentinel.Unknown):
                    sentinel.verify(code[:n],argc,expected)
            with self.assertRaises(sentinel.Unknown):
                sentinel.verify(code+b"\xc0\x03\x5f\xd6",argc,expected)

    def test_ir_operation_arity_module_scope_and_names(self):
        for name,(unused,op) in LAYOUT.items():
            fragment=op.encode()+b"\nend"
            alternate=b"bitor" if op=="bitand" else b"bitand"
            for mutant in [
                IR.replace(fragment,alternate+b"\nend",1),
                IR.replace(fragment,op.encode()+b"\nconst 0\nadd\nend",1),
                IR.replace(b"DURIR 6",b"DURIR 5",1),
                IR.replace(b"fn main 189 190",b"fn main 189 190 a"),
                IR.replace(b"fn main 189 190\nconst 0",b"fn main 189 190\nconst 1\nconst 1\nadd"),
            ]:
                self.assertNotEqual(mutant,IR)
                self.assert_rejected(sentinel.check(mutant,OBJ,name))
        self.assert_rejected(sentinel.check(IR,OBJ,"main"))
        self.assert_rejected(sentinel.check(IR,OBJ,"unknown"))
        for bad in (b"return",b"int",b"sha256",b"main"):
            self.assert_rejected(sentinel.check(IR.replace(b" a b\n",b" "+bad+b" b\n",1),OBJ,"and_bits"))
        self.assert_rejected(sentinel.check(IR.replace(b"arg 0\narg 1\nbitand",b"arg 1\narg 0\nbitand"),OBJ,"and_bits"))
        self.assert_rejected(sentinel.check(IR.replace(b"arg 0\nbitnot",b"arg 0\nneg"),OBJ,"not_bits"))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"set GENESIS_SENTINEL_DUR for real lowering replay")
    def test_source_replay_and_module_denial(self):
        compiler=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            src,ir,obj=(wd/n for n in ("sample.dur","sample.durir","profile.o"))
            src.write_bytes(SOURCE)
            ir.write_bytes(IR)
            obj.write_bytes(OBJ)
            for func in LAYOUT:
                r=verify_source.replay(compiler,src,ir,obj,func)
                self.assertEqual((r["source_ir_match"],r["status"]),(True,"VERIFIED_LEAF"),r)
            m=verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((m["source_ir_match"],m["status"],m["functions"]),(True,"UNVERIFIED",[]),m)
            self.assertEqual(m["counts"]["verified"],0)
            src.write_bytes(SOURCE.replace(b"a & b",b"a | b",1))
            r=verify_source.replay(compiler,src,ir,obj,"and_bits")
            self.assertEqual((r["source_ir_match"],r["status"]),(False,"SOURCE_IR_MISMATCH"),r)
            self.assertEqual((ir.read_bytes(),obj.read_bytes()),(IR,OBJ))


if __name__=="__main__":
    unittest.main()
