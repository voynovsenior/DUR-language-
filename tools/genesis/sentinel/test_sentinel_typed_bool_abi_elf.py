import base64
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import tempfile
import unittest
import sentinel_typed_bool_abi_elf as s

F=Path(__file__).parent/"fixtures";SRC=(F/"typed-bool-abi.dur").read_bytes()
IR=(F/"typed-bool-abi.durir").read_bytes()
OBJ=base64.b64decode((F/"typed-bool-abi.elf.b64").read_bytes())
HASH="ea3dac18f25f1463c8b1737ea8cbcdc1589caa4d8f6821ca36cfbf1ffbd0c89c"
LAYOUT={"eqv":(64,34),"identity":(112,22),"nev":(160,31),"notv":(192,25)}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC")

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r);self.assertNotIn("proof_kind",r)
    def test_exact_leaf_scope(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,(offset,size) in LAYOUT.items():
            r=s.check(IR,OBJ,name)
            self.assertEqual((r["status"],r["object_offset"],r["checked_bytes"]),("VERIFIED_LEAF",offset,size))
        self.refused(s.check(IR,OBJ,"main"))
        m=bytearray(OBJ);m[LAYOUT["nev"][0]]^=1
        self.assertEqual(s.check(IR,bytes(m),"eqv")["status"],"VERIFIED_LEAF")
        self.refused(s.check(IR,bytes(m),"nev"))
    def test_all_selected_bit_mutants(self):
        n=0
        for name,(offset,size) in LAYOUT.items():
            for i,b in itertools.product(range(offset,offset+size),range(8)):
                m=bytearray(OBJ);m[i]^=1<<b
                self.refused(s.check(IR,bytes(m),name)); n+=1
        self.assertEqual(n,896)
    def test_all_truncations_and_metadata(self):
        for name in LAYOUT:
            for n in range(len(OBJ)):
                self.refused(s.check(IR,OBJ[:n],name))
        shoff=struct.unpack_from("<Q",OBJ,40)[0]
        for offset in (0,4,5,16,18,40,52,58,60,62):
            m=bytearray(OBJ);m[offset]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
        for section in range(7):
            for field in (0,4,8,16,24,32,40,44,48,56):
                m=bytearray(OBJ);m[shoff+64*section+field]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
    def test_ir_mutants(self):
        for bad in (IR.replace(b"arg 0\narg 1\neq",b"arg 1\narg 0\neq",1),
                    IR.replace(b"\neq\n",b"\nne\n",1),IR.replace(b"\neq\n",b"\nlt\n",1),
                    IR.replace(b"bool a:bool b:bool",b"bool a:i64 b:bool",1),
                    IR.replace(b"bool a:bool b:bool",b"i64 a:bool b:bool",1),
                    IR.replace(b"bool a:bool b:bool",b"bool a:bool a:bool",1),
                    IR.replace(b"\neq\n",b"\ncall 0\n",1),IR.replace(b"\neq\n",b"\neq\nnot\n",1),IR[:-1],IR+b"\n"):
            self.assertNotEqual(bad,IR);self.refused(s.check(bad,OBJ,"eqv"))

@unittest.skipUnless(VM and LLC,"explicit actual compiler and LLVM required")
class Replay(unittest.TestCase):
    def test_regeneration_and_source_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);a=p/"test.dur";i=p/"test.durir";l=p/"test.ll";o=p/"test.o"
            a.write_bytes(SRC);i.write_bytes(subprocess.check_output([VM,"typed","ir",a]))
            self.assertEqual(i.read_bytes(),IR)
            l.write_bytes(subprocess.check_output([VM,"typed","llvm",a,"--target","x86_64-linux"]))
            subprocess.run([LLC,"-O2","-filetype=obj",l,"-o",o],check=True)
            self.assertEqual(o.read_bytes(),OBJ)
            for name in LAYOUT:
                r=s.check_files(i,o,name,source=a,dur=Path(VM))
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True),r)
            a.write_bytes(SRC.replace(b"a == b",b"a != b"))
            self.assertEqual(s.check_files(i,o,"eqv",source=a,dur=Path(VM))["status"],"SOURCE_IR_MISMATCH")

@unittest.skipUnless(CC and VM and platform.system()=="Linux" and platform.machine()=="x86_64","native Linux x86_64+VM")
class Native(unittest.TestCase):
    def test_exhaustive_byte_domains_and_canonical_original_vm(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name in LAYOUT:self.assertEqual(s.check(IR,OBJ,name)["status"],"VERIFIED_LEAF")
        driver=r"""
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
extern int32_t dur8_eqv(uint8_t,uint8_t,uint8_t*),dur8_nev(uint8_t,uint8_t,uint8_t*);
extern int32_t dur8_identity(uint8_t,uint8_t*),dur8_notv(uint8_t,uint8_t*);
int main(void) {
  unsigned n=0;
  for(unsigned a=0;a<256;a++) {
    for(unsigned k=0;k<2;k++){
      uint8_t out[3]={0xab,0x55,0xcd};
      int32_t status=(k?dur8_notv:dur8_identity)((uint8_t)a,out+1);
      assert(out[0]==0xab && out[2]==0xcd);
      if(a>1) assert(status==1 && out[1]==0x55); else {
        assert(status==0 && out[1]==(k?!a:a)); printf("%u %u -1 %u\n",k,a,out[1]);
      } n++;
    }
    for(unsigned b=0;b<256;b++) for(unsigned k=0;k<2;k++){
      uint8_t out[3]={0xab,0x55,0xcd};
      int32_t status=(k?dur8_nev:dur8_eqv)((uint8_t)a,(uint8_t)b,out+1);
      assert(out[0]==0xab && out[2]==0xcd);
      if(a>1 || b>1) assert(status==1 && out[1]==0x55); else {
        assert(status==0 && out[1]==(k?(a!=b):(a==b))); printf("%u %u %u %u\n",k+2,a,b,out[1]);
      } n++;
    }
  }
  printf("count %u\n",n);
}
"""
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);c=p/"test.c";o=p/"test.o";exe=p/"test";i=p/"test.durir"
            c.write_text(driver);o.write_bytes(OBJ);i.write_bytes(IR)
            subprocess.run([CC,"-Wall","-Wextra","-Werror","-O2",c,o,"-o",exe],check=True)
            rows=subprocess.check_output([exe],text=True).splitlines();self.assertEqual(rows[-1],"count 131584");self.assertEqual(len(rows),13)
            for row in rows[:-1]:
                k,a,b,want=map(int,row.split())
                args=["--function",("identity","notv","eqv","nev")[k],"--arg",str(bool(a)).lower(),"--trace","0"]
                if b!=-1:args+=["--arg",str(bool(b)).lower()]
                r=json.loads(subprocess.check_output([VM,"typed","run",i,*args]))
                self.assertEqual(r["outcome"],"returned");self.assertEqual(r["value"]["bool"],bool(want))
