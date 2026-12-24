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
import sentinel_typed_bool_abi_macho as s

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-bool-abi.dur").read_bytes()
IR=(F/"typed-bool-abi.durir").read_bytes()
OBJ=base64.b64decode((F/"typed-bool-abi-arm64.macho.b64").read_bytes())
HASH="3b645df0461573121478e5e6ba169d617d8ae96c41694635688cb8a6597f6839"
NAMES=("eqv","identity","nev","notv")
LAYOUT={"eqv":(392,52),"identity":(444,36),"nev":(496,48),"notv":(544,32)}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC")


class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_leaf_and_scope(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,size) in LAYOUT.items():
            r=s.check(IR,OBJ,name)
            self.assertEqual((r["status"],r["checked_bytes"],r["object_offset"]),("VERIFIED_LEAF",size,offset))
        self.refused(s.check(IR,OBJ,"main"))
        m=bytearray(OBJ);m[LAYOUT["nev"][0]]^=1
        self.assertEqual(s.check(IR,bytes(m),"eqv")["status"],"VERIFIED_LEAF")
        self.refused(s.check(IR,bytes(m),"nev"))
    def test_all_selected_bit_mutants(self):
        n=0
        for name,(offset,size) in LAYOUT.items():
            for i,b in itertools.product(range(offset,offset+size),range(8)):
                m=bytearray(OBJ);m[i]^=1<<b
                self.refused(s.check(IR,bytes(m),name));n+=1
        self.assertEqual(n,1344)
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
                    IR.replace(b"bool a:bool b:bool",b"bool a:i64 b:bool",1),
                    IR.replace(b"bool a:bool b:bool",b"i64 a:bool b:bool",1),
                    IR.replace(b"bool a:bool b:bool",b"bool a:bool a:bool",1),
                    IR.replace(b"\neq\n",b"\ncall 0\n",1),IR.replace(b"\neq\n",b"\neq\nnot\n",1),IR[:-1],IR+b"\n"):
            self.assertNotEqual(bad,IR);self.refused(s.check(bad,OBJ,"eqv"))

def interpreted_abi(code,a,b,arity):
    # Independent mini-model of actual words, not QEMU or native execution.
    # W0 and W1 are zero-extended uint8 when used as inputs; output pointer is
    # represented by a separate symbolic memory cell and store-counter.
    words=struct.unpack("<"+"I"*(len(code)//4),code)
    w0,w1,w8=a,b,0;pc=0;z=c=False;stores=0;out=0x55
    for _ in range(32):
        word=words[pc]
        if word in (0x7100041f,0x7100081f,0x7100083f):
            x=w1 if word==0x7100083f else w0; y=1 if word==0x7100041f else 2
            z=x==y;c=x>=y
        elif word & 0xff000010 == 0x54000000:
            cond=word&15
            taken={2:c,3:not c,8:c and not z,9:not c or z}[cond]
            disp=(word>>5)&0x7ffff
            if disp & 0x40000:disp-=0x80000
            if taken:pc+=disp;continue
        elif word==0x52800020:w0=1
        elif word==0x2a0003e8:w8=w0
        elif word==0x2a1f03e0:w0=0
        elif word==0x4a010108:w8^=w1
        elif word==0x0a280008:w8=w0 & (~w8) & 0xffffffff
        elif word==0x12000108:w8&=1
        elif word in (0x39000028,0x39000048):
            if word!=(0x39000028 if arity==1 else 0x39000048):raise AssertionError("incorrect output pointer")
            stores+=1;out=w8&255
        elif word==0xd65f03c0:return w0,stores,out
        else: raise AssertionError(f"unmodeled instruction {word:08x}")
        pc+=1
        if not 0<=pc<len(words):raise AssertionError("out-of-symbol path")
    raise AssertionError("nontermination")

@unittest.skipUnless(VM,"actual typed VM required")
class ModelVsVm(unittest.TestCase):
    def test_exhaustive_raw_bytes_and_canonical_vm(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"test.durir";p.write_bytes(IR);n=valid=invalid=0
            for name,(offset,size) in LAYOUT.items():
                arity=1 if name in ("identity","notv") else 2
                code=OBJ[offset:offset+size]
                for a,b in itertools.product(range(256),range(256) if arity==2 else (0,)):
                    status,stores,out=interpreted_abi(code,a,b,arity)
                    if a>1 or (arity==2 and b>1):
                        self.assertEqual((status,stores,out),(1,0,0x55));invalid+=1
                    else:
                        want={"eqv":a==b,"nev":a!=b,"identity":bool(a),"notv":not a}[name]
                        self.assertEqual((status,stores,out),(0,1,int(want)))
                        args=["--function",name,"--arg",str(bool(a)).lower(),"--trace","0"]
                        if arity==2:args+=["--arg",str(bool(b)).lower()]
                        v=json.loads(subprocess.check_output([VM,"typed","run",p,*args]))
                        self.assertEqual(v["outcome"],"returned");self.assertEqual(v["value"]["bool"],want);valid+=1
                    n+=1
            self.assertEqual((n,valid,invalid),(131584,12,131572))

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
