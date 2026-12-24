"""Mutation and replay controls for exact narrow checked ARM64 shift leaves."""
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
SOURCE=(FIX/"shifts.dur").read_bytes()
IR=(FIX/"shifts.durir").read_bytes()
OBJ=base64.b64decode((FIX/"shifts.macho.b64").read_bytes())
HASH="31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13"
LAYOUT={"left_shift":(392,44,"shl"),"right_shift":(452,36,"shr")}


def substitute(raw,old,new):
    if old not in raw: raise AssertionError("mutation did not apply")
    return raw.replace(old,new,1)


class CheckedShifts(unittest.TestCase):
    def assert_refused(self,result):
        self.assertEqual(result["status"],"UNVERIFIED",result)
        self.assertNotIn("proof_kind",result)
        self.assertNotIn("checked_bytes",result)

    def test_exact_pinned_machine_leaves(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,size,kind) in LAYOUT.items():
            body,base=sentinel.function_bytes(OBJ,name)
            self.assertEqual((base,len(body)),(offset,size))
            result=sentinel.check(IR,OBJ,name,SOURCE)
            self.assertEqual((result["status"],result["profile"],result["object_offset"],
                              result["checked_bytes"],result["proof_kind"]),
                             ("VERIFIED_LEAF",sentinel.PROFILE_IR7,offset,size,"checked-"+kind),result)
            self.assertEqual(result["object_sha256"],HASH)
            self.assertEqual(result["source_sha256"],hashlib.sha256(SOURCE).hexdigest())
        self.assert_refused(sentinel.check(IR,OBJ,"main"))

    def test_every_single_bit_in_complete_selected_symbol(self):
        count=0
        for name,(offset,size,_) in LAYOUT.items():
            for at in range(offset,offset+size):
                for bit in range(8):
                    sample=bytearray(OBJ); sample[at]^=1<<bit
                    with self.subTest(name=name,offset=at-offset,bit=bit):
                        self.assert_refused(sentinel.check(IR,sample,name,SOURCE))
                    count+=1
        self.assertEqual(count,640)

    def test_every_truncated_object_prefix(self):
        count=0
        for name in LAYOUT:
            for n in range(len(OBJ)):
                with self.subTest(name=name,length=n):
                    self.assert_refused(sentinel.check(IR,OBJ[:n],name))
                count+=1
        self.assertEqual(count,2*len(OBJ))

    def test_symbol_truncation_or_extra_instruction(self):
        for name,(offset,size,_) in LAYOUT.items():
            argc,expected,_=sentinel.target(IR,name)
            code=OBJ[offset:offset+size]
            for n in range(size):
                with self.subTest(name=name,length=n),self.assertRaises(sentinel.Unknown):
                    sentinel.verify(code[:n],argc,expected)
            with self.assertRaises(sentinel.Unknown):
                sentinel.verify(code+b"\xc0\x03\x5f\xd6",argc,expected)

    def test_invalid_or_noncanonical_ir(self):
        for name,(_,_,kind) in LAYOUT.items():
            op=kind.encode()
            before=b"arg 0\narg 1\n"+op+b"\nend"
            alternate=b"shr" if op==b"shl" else b"shl"
            cases=[
                substitute(IR,b"DURIR 7",b"DURIR 6"),
                substitute(IR, before,b"arg 1\narg 0\n"+op+b"\nend"),
                substitute(IR, before,b"arg 0\narg 1\n"+alternate+b"\nend"),
                substitute(IR, before,b"arg 0\nconst 1\n"+op+b"\nend"),
                substitute(IR, before,b"arg 0\narg 2\n"+op+b"\nend"),
                substitute(IR, before,b"arg 0\narg 1\n"+op+b"\nconst 1\nadd\nend"),
                substitute(IR, b"const 0\nend",b"const 1\nconst 2\nadd\nend"),
                substitute(IR, b"const 0\nend",b"const 1\nconst 1\neq\nbrfalse 6\nconst 1\nret\nconst 0\nret\nend"),
                substitute(IR,b"value count",b"value value"),
                substitute(IR,b"value count",b"value int"),
                substitute(IR,b"fn main",b"fn zmain"),
                substitute(IR,b"fn left_shift",b"fn zleft_shift"),
                IR[:-1],
            ]
            for bad in cases:
                with self.subTest(name=name,mutant=bad[:100]):
                    self.assert_refused(sentinel.check(bad,OBJ,name))
        self.assert_refused(sentinel.check(IR,OBJ,"missing"))
        self.assert_refused(sentinel.check(b"DURIR 7 i64-checked\nfn main 0 1\nconst 42\nend\n",OBJ,"main"))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"set exact Genesis CLI for real source replay")
    def test_actual_compiler_replay_and_refusals(self):
        compiler=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td); src,ir,obj=(wd/n for n in ("shifts.dur","shifts.durir","shifts.o"))
            src.write_bytes(SOURCE); ir.write_bytes(IR); obj.write_bytes(OBJ)
            for name,(offset,size,kind) in LAYOUT.items():
                result=verify_source.replay(compiler,src,ir,obj,name)
                self.assertEqual((result["source_ir_match"],result["status"],result["checked_bytes"]),
                                 (True,"VERIFIED_LEAF",size),result)
                self.assertEqual(result["compiler_sha256"],hashlib.sha256(compiler.read_bytes()).hexdigest())
                mutated=bytearray(OBJ);mutated[offset]^=1
                obj.write_bytes(mutated)
                refused=verify_source.replay(compiler,src,ir,obj,name)
                self.assertTrue(refused["source_ir_match"])
                self.assert_refused(refused)
                obj.write_bytes(OBJ)
            aggregate=verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((aggregate["source_ir_match"],aggregate["status"],aggregate["functions"]),
                             (True,"UNVERIFIED",[]),aggregate)
            self.assertEqual(aggregate["counts"]["verified"],0)
            src.write_bytes(substitute(SOURCE,b"value << count",b"count << value"))
            mismatch=verify_source.replay(compiler,src,ir,obj,"left_shift")
            self.assertEqual((mismatch["source_ir_match"],mismatch["status"]),(False,"SOURCE_IR_MISMATCH"),mismatch)


if __name__=="__main__":
    unittest.main()
