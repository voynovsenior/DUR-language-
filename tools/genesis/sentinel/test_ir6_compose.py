"""IR6 truth-table equivalence over up to three bit-pattern inputs."""
import base64
import hashlib
import itertools
import os
from pathlib import Path
import tempfile
import unittest

import sentinel
import verify_source
import verify_module

FIX=Path(__file__).parent/"fixtures"
SOURCE=(FIX/"bitwise-compose.dur").read_bytes()
IR=(FIX/"bitwise-compose.durir").read_bytes()
OBJ=base64.b64decode((FIX/"bitwise-compose.macho.b64").read_bytes())
HASH="36f542dfe42d85f3ddd4437122eaed2dbcd6a58150f7d0e7d252514a071561c0"
LAYOUT={"and_not":(392,16,2,lambda a,b:a & (1-b)),
        "mix_three":(424,24,3,lambda a,b,c:(a&b)|(a^c)),
        "nand_bits":(448,20,2,lambda a,b:1-(a&b)),
        "or_not":(468,16,2,lambda a,b:a|(1-b)),
        "simplify":(484,12,2,lambda a,b:b),
        "twice_not":(496,16,1,lambda a:a),
        "xor_not":(512,16,2,lambda a,b:a^(1-b))}


class TruthTableLeaves(unittest.TestCase):
    def assert_rejected(self,result):
        self.assertEqual(result["status"],"UNVERIFIED",result)
        self.assertNotIn("proof_kind",result)
        self.assertNotIn("checked_bytes",result)

    def test_exact_pinned_objects_and_independent_boolean_oracles(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,size,arity,oracle) in LAYOUT.items():
            code,base=sentinel.function_bytes(OBJ,name)
            self.assertEqual((base,len(code)),(offset,size))
            argc,expected,_=sentinel.target(IR,name)
            # Independent product of Boolean values; reverse tuple for
            # table indices whose low-order bit is input a.
            table=sum(oracle(*values[::-1])<<n
                      for n,values in enumerate(itertools.product((0,1),repeat=arity)))
            self.assertEqual((argc,expected),(arity,("bit-table",table)))
            r=sentinel.check(IR,OBJ,name,SOURCE)
            self.assertEqual((r["profile"],r["status"],r["proof_kind"],
                              r["checked_bytes"],r["object_offset"]),
                             (sentinel.PROFILE_IR6_COMPOSE,"VERIFIED_LEAF",
                              "bitwise-truth-table",size,offset),r)
            self.assertEqual(r["object_sha256"],HASH)
            self.assertEqual(r["ir_sha256"],hashlib.sha256(IR).hexdigest())

    def test_single_bit_mutations_accept_only_identified_equivalent_programs(self):
        # Seven zeroing variants MOV W0,WZR -> ORR X0,XZR,XZR and
        # one independently equivalent identity:
        # (c&b)|(a^c) == (a&b)|(a^c), since XOR is 1 iff a!=c.
        for a,b,c in itertools.product((0,1),repeat=3):
            self.assertEqual((c&b)|(a^c),(a&b)|(a^c))
        allowed=set()
        count=0
        for name,(base,size,argc,_) in LAYOUT.items():
            for j in range(size):
                for bit in range(8):
                    mutant=bytearray(OBJ)
                    mutant[base+j]^=1<<bit
                    r=sentinel.check(IR,mutant,name)
                    word_at=j//4*4
                    before=int.from_bytes(OBJ[base+word_at:base+word_at+4],"little")
                    after=int.from_bytes(mutant[base+word_at:base+word_at+4],"little")
                    equivalent=(before,after)==(0x2a1f03e0,0xaa1f03e0) or (
                        name=="mix_three" and word_at==0 and
                        (before,after)==(0x8a010008,0x8a010048))
                    if equivalent:
                        self.assertEqual(r["status"],"VERIFIED_LEAF",r)
                        allowed.add((name,word_at,before,after))
                    else:
                        self.assert_rejected(r)
                    count+=1
        self.assertEqual((count,len(allowed)),(960,8))

    def test_truncation_and_control_memory_bounds(self):
        for name in LAYOUT:
            code,_=sentinel.function_bytes(OBJ,name)
            argc,expected,_=sentinel.target(IR,name)
            for n in range(len(code)):
                with self.assertRaises(sentinel.Unknown):
                    sentinel.verify(code[:n],argc,expected)
            for mutant in [
                # Extra instructions after return; duplicate store; early RET;
                # shifted register; ORRS/ANDS-like flag-setting or 32-bit op;
                # unknown register use, pointer write and output offset +8.
                code+b"\xc0\x03\x5f\xd6",
                code[:-4]+code[-8:],
                b"\xc0\x03\x5f\xd6"+code,
                (0x8a010408).to_bytes(4,"little")+code,
                (0xea010008).to_bytes(4,"little")+code,
                (0x0a010008).to_bytes(4,"little")+code,
                (0xaa1f03f0).to_bytes(4,"little")+code,
                (0xaa1f03e0|argc).to_bytes(4,"little")+code,
                code[:-8]+(int.from_bytes(code[-8:-4],"little")|0x400).to_bytes(4,"little")+code[-4:]
            ]:
                with self.assertRaises(sentinel.Unknown):
                    sentinel.verify(mutant,argc,expected)
            for n in range(len(OBJ)):
                self.assert_rejected(sentinel.check(IR,OBJ[:n],name))

    def test_ir_boundary_and_semantic_mismatch(self):
        # Source composition changes from and-not to OR-not: same arity,
        # valid expression, different Boolean table. Machine is unchanged.
        self.assert_rejected(sentinel.check(IR.replace(b"bitnot\nbitand",b"bitnot\nbitor",1),OBJ,"and_not"))
        self.assert_rejected(sentinel.check(IR,OBJ,"main"))
        self.assert_rejected(sentinel.check(IR.replace(b"DURIR 6",b"DURIR 5",1),OBJ,"mix_three"))
        for bad in [b"bitnot\nadd",b"const 0\nbitand",b"bitnot\nbitand\nbitnot"*9]:
            self.assert_rejected(sentinel.check(IR.replace(b"bitnot\nbitand",bad,1),OBJ,"and_not"))
        self.assert_rejected(sentinel.check(IR.replace(b" a b c\n",b" a b c d\n",1),OBJ,"mix_three"))
        self.assert_rejected(sentinel.check(IR.replace(b"arg 0\narg 1\nbitnot\nbitand",b"arg 0\narg 1\nbitand",1),OBJ,"and_not"))
        # Retain exact direct-template rejection even for equivalent zeroing.
        direct=base64.b64decode((FIX/"bitwise.macho.b64").read_bytes())
        direct_ir=(FIX/"bitwise.durir").read_bytes()
        mutant=bytearray(direct); mutant[392+7]^=0x80
        self.assert_rejected(sentinel.check(direct_ir,mutant,"and_bits"))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"set GENESIS_SENTINEL_DUR for real lowering replay")
    def test_source_replay_and_module_denial(self):
        compiler=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            src,ir,obj=(wd/n for n in ("sample.dur","sample.durir","profile.o"))
            src.write_bytes(SOURCE); ir.write_bytes(IR); obj.write_bytes(OBJ)
            for name in LAYOUT:
                r=verify_source.replay(compiler,src,ir,obj,name)
                self.assertEqual((r["source_ir_match"],r["status"]),(True,"VERIFIED_LEAF"),r)
            m=verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((m["source_ir_match"],m["status"],m["functions"]),(True,"UNVERIFIED",[]),m)
            src.write_bytes(SOURCE.replace(b"a & ~b",b"a | ~b",1))
            self.assertEqual(verify_source.replay(compiler,src,ir,obj,"and_not")["status"],"SOURCE_IR_MISMATCH")


if __name__=="__main__":
    unittest.main()
