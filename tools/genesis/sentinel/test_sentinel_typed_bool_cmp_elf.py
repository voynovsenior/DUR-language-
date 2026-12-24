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
import sentinel_typed_bool_cmp_elf as s

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-cmp.dur").read_bytes()
IR=(F/"typed-cmp.durir").read_bytes()
OBJ=base64.b64decode((F/"typed-cmp.elf.b64").read_bytes())
HASH="df3b14212d8ef6ec617a78949a1fb6fb5b02329da5674ffac3274b72d2a7c72f"
NAMES=("eqv","gev","gtv","lev","ltv","nev")
LAYOUT=dict(zip(NAMES,[64,80,96,112,128,160]))
VM=os.getenv("GENESIS_SENTINEL_DUR"); LLC=os.getenv("GENESIS_SENTINEL_LLC"); CC=os.getenv("GENESIS_SENTINEL_CC")

class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r); self.assertNotIn("proof_kind",r)
    def test_exact_leaf_and_scope(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name,offset in LAYOUT.items():
            r=s.check(IR,OBJ,name)
            self.assertEqual((r["status"],r["checked_bytes"],r["object_offset"]),("VERIFIED_LEAF",9,offset))
        self.refused(s.check(IR,OBJ,"main"))
        mutated=bytearray(OBJ);mutated[LAYOUT["nev"]]^=1
        self.assertEqual(s.check(IR,bytes(mutated),"eqv")["status"],"VERIFIED_LEAF")
        self.refused(s.check(IR,bytes(mutated),"nev"))
    def test_all_selected_one_bit_mutants(self):
        n=0
        for name,offset in LAYOUT.items():
            for i,b in itertools.product(range(offset,offset+9),range(8)):
                m=bytearray(OBJ);m[i]^=1<<b
                self.refused(s.check(IR,bytes(m),name)); n+=1
        self.assertEqual(n,432)
    def test_all_object_prefixes_and_metadata(self):
        for name in NAMES:
            for n in range(len(OBJ)):
                self.refused(s.check(IR,OBJ[:n],name))
        shoff=struct.unpack_from("<Q",OBJ,40)[0]
        for offset in (0,4,5,16,18,40,52,58,60,62):
            m=bytearray(OBJ);m[offset]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
        for section in range(7):
            for field in (0,4,8,16,24,32,40,44,48,56):
                m=bytearray(OBJ);m[shoff+64*section+field]^=1;self.refused(s.check(IR,bytes(m),"eqv"))
    def test_ir_and_semantic_mutants(self):
        for bad in (IR.replace(b"arg 0\narg 1\neq",b"arg 1\narg 0\neq",1),
                    IR.replace(b"\neq\n",b"\nne\n",1), IR.replace(b"\neq\n",b"\nlt\n",1),
                    IR.replace(b"bool a:i64 b:i64",b"bool a:bool b:i64",1),
                    IR.replace(b"bool a:i64 b:i64",b"i64 a:i64 b:i64",1),
                    IR.replace(b"bool a:i64 b:i64",b"bool a:i64 a:i64",1),
                    IR.replace(b"\neq\n",b"\nadd\n",1),IR.replace(b"\neq\n",b"\ncall 0\n",1),
                    IR.replace(b"\neq\n",b"\neq\nnot\n",1), IR[:-1],IR+b"\n"):
            self.assertNotEqual(bad,IR); self.refused(s.check(bad,OBJ,"eqv"))
        self.refused(s.check(None,OBJ,"eqv"));self.refused(s.check(IR,None,"eqv"))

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
            for name in NAMES:
                r=s.check_files(i,o,name,source=a,dur=Path(VM))
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True),r)
            a.write_bytes(SRC.replace(b"a == b",b"a != b"))
            self.assertEqual(s.check_files(i,o,"eqv",source=a,dur=Path(VM))["status"],"SOURCE_IR_MISMATCH")

@unittest.skipUnless(CC and VM and platform.system()=="Linux" and platform.machine()=="x86_64","native Linux x86_64")
class Native(unittest.TestCase):
    def test_native_pinned_and_original_vm_match(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name in NAMES:self.assertEqual(s.check(IR,OBJ,name)["status"],"VERIFIED_LEAF")
        driver=r"""
#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <inttypes.h>
extern int32_t dur8_eqv(int64_t,int64_t,uint8_t*),dur8_gev(int64_t,int64_t,uint8_t*),dur8_gtv(int64_t,int64_t,uint8_t*),dur8_lev(int64_t,int64_t,uint8_t*),dur8_ltv(int64_t,int64_t,uint8_t*),dur8_nev(int64_t,int64_t,uint8_t*);
int main(void) {
  int32_t (*fn[])(int64_t,int64_t,uint8_t*)={dur8_eqv,dur8_gev,dur8_gtv,dur8_lev,dur8_ltv,dur8_nev};
  int64_t vals[]={INT64_MIN,INT64_MIN+1,-2,-1,0,1,2,INT64_MAX-1,INT64_MAX};
  for(unsigned i=0;i<9;i++)for(unsigned j=0;j<9;j++){
    int64_t a=vals[i],b=vals[j]; int expect[]={a==b,a>=b,a>b,a<=b,a<b,a!=b};
    for(unsigned k=0;k<6;k++){
      uint8_t out[3]={0xab,0x55,0xcd};
      assert(fn[k](a,b,out+1)==0 && out[0]==0xab && out[2]==0xcd && out[1]==expect[k]);
      printf("%u %"PRId64" %"PRId64" %u\n",k,a,b,out[1]);
    }
  }
}
"""
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); c=p/"test.c"; o=p/"test.o"; exe=p/"test"; i=p/"test.durir"
            c.write_text(driver);o.write_bytes(OBJ);i.write_bytes(IR)
            subprocess.run([CC,"-Wall","-Wextra","-Werror","-O2",c,o,"-o",exe],check=True)
            rows=subprocess.check_output([exe],text=True).splitlines();self.assertEqual(len(rows),486)
            for row in rows:
                k,a,b,value=map(int,row.split())
                r=json.loads(subprocess.check_output([VM,"typed","run",i,"--function",NAMES[k],"--arg",str(a),"--arg",str(b),"--trace","0"]))
                self.assertEqual(r["outcome"],"returned");self.assertEqual(r["value"]["bool"],bool(value))
