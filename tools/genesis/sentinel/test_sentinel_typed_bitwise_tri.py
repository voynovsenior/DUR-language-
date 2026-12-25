"""Actual LLVM19 three-input bitwise composition leaves and strict negative controls."""
import base64
import hashlib
import itertools
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sentinel_typed_bitwise_tri as s
import sentinel_typed_report as report

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-bitwise-tri.dur").read_bytes()
IR=(F/"typed-bitwise-tri.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-bitwise-tri.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-bitwise-tri.elf.b64").read_bytes())}
HASH={s.ARM:"30bd28b13987d14b1e62863df5422cf74ffe02bc23bcc1f7831bffd5c537faa9",
      s.X64:"6fa80798208f0cd6d4c611c99a82872439ad2e2dffb8412e2b04a5db0fe69746"}
OPS={"and3":lambda a,b,c:a&b&c,"maj":lambda a,b,c:(a&b)|(b&c)|(a&c),
     "mask":lambda a,b,c:(a&c)|(b&~c),"mixed":lambda a,b,c:(a|b)&c,
     "mixor":lambda a,b,c:(a&b)|c,"mixxor":lambda a,b,c:(a&b)^c,
     "or3":lambda a,b,c:a|b|c,"xor3":lambda a,b,c:a^b^c}
ARM_SIZES={"and3":20,"maj":32,"mask":24,"mixed":20,"mixor":20,"mixxor":20,"or3":20,"xor3":20}
X64_SIZES={"and3":12,"maj":24,"mask":15,"mixed":12,"mixor":12,"mixxor":12,"or3":12,"xor3":12}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC")
VALUES=(-2**63,-2**63+1,-0x3333333333333333,-1,0,1,0x5555555555555555,2**63-2,2**63-1)
class Boundary(unittest.TestCase):
    def refused(self,r):
        self.assertEqual(r["status"],"UNVERIFIED",r)
        self.assertNotIn("proof_kind",r)
        self.assertNotIn("checked_bytes",r)
    def test_exact_pins_cross_target_and_all_selected_bits(self):
        count=0
        for target,obj in OBJECTS.items():
            self.assertEqual(hashlib.sha256(obj).hexdigest(),HASH[target])
            other=OBJECTS[s.X64 if target==s.ARM else s.ARM]
            for i,n in enumerate(OPS):
                r=s.check(IR,obj,n,target)
                size=ARM_SIZES[n] if target==s.ARM else X64_SIZES[n]
                off=r["object_offset"]
                self.assertEqual((r["status"],r["object_offset"],r["checked_bytes"]),("VERIFIED_LEAF",off,size),r)
                self.refused(s.check(IR,other,n,target))
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,2296)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"bitand\narg 2\nbitand",b"bitand\narg 2\nbitor",1),
                  IR.replace(b"bitand\narg 2\nbitand",b"bitand\narg 2\nadd",1),
                  IR.replace(b"arg 0\narg 1",b"arg 1\narg 0",1),
                  IR.replace(b"i64 a:i64 b:i64 c:i64",b"i64 a:i64 b:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64 c:i64",b"i64 a:i64 b:i64 c:bool",1),
                  IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"and3",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"and3",target))
            self.refused(s.check(IR,obj+b"\0","and3",target))
            self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[s.check(IR,obj,"maj",target)["object_offset"]]^=1
            self.assertEqual(s.check(IR,bytes(m),"and3",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"maj",target))
    def test_eight_row_independent_oracle_and_false_template_mapping(self):
        for target,obj in OBJECTS.items():
            for n,op in OPS.items():
                r=s.check(IR,obj,n,target)
                self.assertEqual(r["bit_truth_table"],[op(a,b,c)&1 for a,b,c in itertools.product((0,1),repeat=3)])
            # A hypothetical template mapping defect: swap AND3 code
            # with OR3 code of identical extent, and mutate actual
            # object to that exact wrong template. Exact-byte check alone
            # would pass, but independently decoded truth table must fail.
            _,expressions=s.parse(IR,"and3",target)
            f=expressions["and3"];i=expressions["or3"]
            fkind,_,_=s.SHAPES[f];_,ac,xc=s.SHAPES[i]
            offset=s.check(IR,obj,"and3",target)["object_offset"]
            other=s.check(IR,obj,"or3",target)["object_offset"]
            size=s.check(IR,obj,"and3",target)["checked_bytes"]
            m=bytearray(obj);m[offset:offset+size]=obj[other:other+size]
            with patch.dict(s.SHAPES,{f:(fkind,ac,xc)}):
                r=s.check(IR,bytes(m),"and3",target)
                self.refused(r);self.assertIn("truth table differs",r["reason"])

@unittest.skipUnless(VM and LLC,"explicit actual compiler and LLVM required")
class Native(unittest.TestCase):
    def test_rebuild_actual_objects_and_report(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/"a.dur";src.write_bytes(SRC);ll=p/"a.ll";obj=p/"a.o"
            self.assertEqual(subprocess.check_output([VM,"typed","ir",src]),IR)
            for target,expected in OBJECTS.items():
                ll.write_bytes(subprocess.check_output([VM,"typed","llvm",src,"--target",target]))
                subprocess.run([LLC,"-O2","-filetype=obj",ll,"-o",obj],check=True)
                self.assertEqual(obj.read_bytes(),expected)
                for n in OPS:
                    r=report.inspect_report(src,compiler=Path(VM),compiler_sha256=hashlib.sha256(Path(VM).read_bytes()).hexdigest(),
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-bitwise-tri")
                    self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
                    self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
    @unittest.skipUnless(CC and platform.system()=="Linux" and platform.machine()=="x86_64","actual native Linux x64")
    def test_native_x64_vm_and_independent_oracle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);obj=p/"a.o";obj.write_bytes(OBJECTS[s.X64]);ir=p/"a.durir";ir.write_bytes(IR);driver=p/"driver.c";exe=p/"driver"
            driver.write_text("#include <stdint.h>\n#include <stdio.h>\n#include <inttypes.h>\n"+
                "\n".join(f"extern int dur8_{n}(int64_t,int64_t,int64_t,int64_t*);" for n in OPS)+
                "\nint main(void){int i;int64_t a,b,c,o;while(scanf(\"%d %\" SCNd64 \" %\" SCNd64 \" %\" SCNd64,&i,&a,&b,&c)==4){int status;switch(i){"+
                "".join(f"case {i}:status=dur8_{n}(a,b,c,&o);break;" for i,n in enumerate(OPS))+
                "default:return 1;}printf(\"%d %\" PRId64 \"\\n\",status,o);}return 0;}")
            subprocess.run([CC,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            vectors=[(i,n,a,b,c) for i,n in enumerate(OPS) for a,b,c in itertools.product(VALUES,repeat=3)]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b} {c}\n" for i,n,a,b,c in vectors).encode()).decode().splitlines()
            self.assertEqual(len(rows),5832)
            for row,(_,n,a,b,c) in zip(rows,vectors):
                expected=OPS[n](a,b,c)
                self.assertEqual(row,f"0 {expected}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b),"--arg",str(c)]))
                self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(expected)}))

if __name__=="__main__":unittest.main()
