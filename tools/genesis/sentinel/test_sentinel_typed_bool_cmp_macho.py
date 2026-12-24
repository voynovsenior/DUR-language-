import base64
import hashlib
import itertools
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import sentinel_typed_bool_cmp_macho as s

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-cmp.dur").read_bytes()
IR=(F/"typed-cmp.durir").read_bytes()
OBJ=base64.b64decode((F/"typed-cmp-arm64.macho.b64").read_bytes())
HASH="c49c8c53dbd07cb8fab1542899d25547101cd53599ff2252a2f43ca2a013ead1"
NAMES=("eqv","gev","gtv","lev","ltv","nev")
LAYOUT=dict(zip(NAMES,[392,412,432,452,472,508]))
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC")


class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_leaf_and_scope(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,offset in LAYOUT.items():
            r=s.check(IR,OBJ,name)
            self.assertEqual((r["status"],r["checked_bytes"],r["object_offset"]),("VERIFIED_LEAF",20,offset))
        self.refused(s.check(IR,OBJ,"main"))
        m=bytearray(OBJ);m[LAYOUT["nev"]]^=1
        self.assertEqual(s.check(IR,bytes(m),"eqv")["status"],"VERIFIED_LEAF")
        self.refused(s.check(IR,bytes(m),"nev"))
    def test_all_selected_bit_mutants(self):
        n=0
        for name,offset in LAYOUT.items():
            for i,b in itertools.product(range(offset,offset+20),range(8)):
                m=bytearray(OBJ);m[i]^=1<<b
                self.refused(s.check(IR,bytes(m),name));n+=1
        self.assertEqual(n,960)
    def test_all_prefixes_and_metadata(self):
        for name in NAMES:
            for n in range(len(OBJ)):
                self.refused(s.check(IR,OBJ[:n],name))
        for off in (0,4,8,12,16,20,24,28,32,36,64,80,96,100,104,144,148,152,156,160,164,168,172,176,180,224,228,232,236,240,244,248,252,256,260,264,268,272,276,280,284,288,292,296,300,304,308,312,316,320,324,328,332,336,340):
            m=bytearray(OBJ);m[off]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
        u=struct.unpack_from("<16s16sQQIIIIIIII",OBJ,184)
        for off in range(u[4],u[6]+8*u[7]):
            m=bytearray(OBJ);m[off]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
        _,_,symoff,nsyms,_,_=struct.unpack_from("<6I",OBJ,288)
        for off in range(symoff,symoff+16*nsyms,16):
            for field in (4,5,6,8):
                m=bytearray(OBJ);m[off+field]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
    def test_ir_mutants(self):
        for bad in (IR.replace(b"arg 0\narg 1\neq",b"arg 1\narg 0\neq",1),
                    IR.replace(b"\neq\n",b"\nne\n",1),IR.replace(b"\neq\n",b"\nlt\n",1),
                    IR.replace(b"bool a:i64 b:i64",b"bool a:bool b:i64",1),
                    IR.replace(b"bool a:i64 b:i64",b"i64 a:i64 b:i64",1),
                    IR.replace(b"bool a:i64 b:i64",b"bool a:i64 a:i64",1),
                    IR.replace(b"\neq\n",b"\ncall 0\n",1),IR.replace(b"\neq\n",b"\neq\nnot\n",1),IR[:-1],IR+b"\n"):
            self.assertNotEqual(bad,IR);self.refused(s.check(bad,OBJ,"eqv"))

def interpreted_compare(code,a,b):
    # Independent mini interpreter of only these actual instruction words.
    # This is NOT a native/emulated execution claim.
    cmp,mov,cset,store,ret=struct.unpack("<5I",code)
    if (cmp,mov,store,ret)!=(0xeb01001f,0x2a1f03e0,0x39000048,0xd65f03c0) or cset & 0xffff0fff != 0x1a9f07e8:
        raise ValueError("outside instruction model")
    mask=(1<<64)-1;aa=a&mask;bb=b&mask
    d=(aa-bb)&mask
    n=bool(d>>63);z=d==0;v=bool(((aa^bb)&(aa^d))>>63)
    # CSINC W8,WZR,WZR,cond sets W8=0 if cond else 1.
    cond=(cset>>12)&15
    cond_true={0:z,1:not z,10:n==v,11:n!=v,12:not z and n==v,13:z or n!=v}[cond]
    return int(not cond_true)

@unittest.skipUnless(VM,"actual typed VM required")
class ModelVsVm(unittest.TestCase):
    def test_actual_words_vs_vm_and_math(self):
        vals=(-(1<<63),-(1<<63)+1,-2,-1,0,1,2,(1<<63)-2,(1<<63)-1)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.durir";p.write_bytes(IR)
            n=0
            for name,(a,b) in itertools.product(NAMES,itertools.product(vals,repeat=2)):
                offset=LAYOUT[name]
                observed=interpreted_compare(OBJ[offset:offset+20],a,b)
                expect={"eqv":a==b,"gev":a>=b,"gtv":a>b,"lev":a<=b,"ltv":a<b,"nev":a!=b}[name]
                self.assertEqual(observed,expect)
                v=json.loads(subprocess.check_output([VM,"typed","run",p,"--function",name,"--arg",str(a),"--arg",str(b),"--trace","0"]))
                self.assertEqual(v["outcome"],"returned");self.assertEqual(v["value"]["bool"],bool(observed));n+=1
            self.assertEqual(n,486)

@unittest.skipUnless(VM and LLC,"explicit actual compiler and LLVM required")
class Replay(unittest.TestCase):
    def test_regeneration_and_source_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);a=p/"test.dur";i=p/"test.durir";l=p/"test.ll";o=p/"test.o"
            a.write_bytes(SRC);i.write_bytes(subprocess.check_output([VM,"typed","ir",a]))
            self.assertEqual(i.read_bytes(),IR)
            l.write_bytes(subprocess.check_output([VM,"typed","llvm",a,"--target","arm64-macos"]))
            subprocess.run([LLC,"-O2","-filetype=obj",l,"-o",o],check=True)
            self.assertEqual(o.read_bytes(),OBJ)
            for name in NAMES:
                r=s.check_files(i,o,name,source=a,dur=Path(VM))
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True),r)
            a.write_bytes(SRC.replace(b"a == b",b"a != b"))
            self.assertEqual(s.check_files(i,o,"eqv",source=a,dur=Path(VM))["status"],"SOURCE_IR_MISMATCH")
