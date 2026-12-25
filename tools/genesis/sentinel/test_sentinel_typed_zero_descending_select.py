"""Actual LLVM19 zero or descending conditional leaves, strict negative controls."""
import base64
import hashlib
import itertools
import json
import operator
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

import sentinel_typed_zero_descending_select as s
import sentinel_typed_report as report

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-zero-descending-select.dur").read_bytes()
IR=(F/"typed-zero-descending-select.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-zero-descending-select.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-zero-descending-select.elf.b64").read_bytes())}
HASH={s.ARM:"748448ec547e1a1cfa988d0d04a828957024a432f4d45056ca63f89cfa930b9e",
      s.X64:"4693cfca2611a147e219c82cd6f7731d4a134678161d891fe15e8c8c7bddc9be"}
OPS={"alt":(operator.gt,50000,32768),"eq":(operator.eq,42,7),"ge":(operator.ge,128,0),
     "gt":(operator.gt,1,0),"le":(operator.le,65535,65534),"lt":(operator.lt,0,5),
     "ne":(operator.ne,9,8),"p2":(operator.eq,0,2),"p3":(operator.ne,32768,0),
     "p4":(operator.gt,0,16),"p5":(operator.ge,4,0),"top":(operator.lt,65535,0),
     "zero":(operator.gt,0,1)}
ARM_SIZES={"alt":28,"eq":28,"ge":24,"gt":20,"le":24,"lt":24,"ne":24,
           "p2":24,"p3":24,"p4":24,"p5":24,"top":24,"zero":20}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC")
VALUES=(-2**63,-2**63+1,-2,-1,0,1,2,2**63-2,2**63-1)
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
            for n,(_,yes,no) in OPS.items():
                r=s.check(IR,obj,n,target)
                size=ARM_SIZES[n] if target==s.ARM else 25
                self.assertEqual((r["status"],r["checked_bytes"]),("VERIFIED_LEAF",size),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,5096)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"brfalse 6",b"brfalse 5",1),IR.replace(b"brfalse 6",b"brfalse 7",1),
                  IR.replace(b"const 50000\nret\nconst 32768\nret",b"const 32768\nret\nconst 50000\nret",1),
                  IR.replace(b"const 50000",b"const 32768",1),IR.replace(b"const 50000",b"const 65536",1),
                  IR.replace(b"const 50000",b"const -1",1),IR.replace(b"const 50000",b"const 050000",1),
                  IR.replace(b"const 50000",b"arg 0",1),IR.replace(b"\ngt\n",b"\nlt\n",1),
                  IR.replace(b"const 50000",b"const 50001",1),
                  IR.replace(b"i64 a:i64 b:i64",b"i64 a:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64",b"bool a:i64 b:i64",1),
                  IR.replace(b"fn main 772 773 i64\nconst 0",b"fn main 772 773 i64\nconst 1",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"alt",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"alt",target))
            self.refused(s.check(IR,obj+b"\0","alt",target));self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[s.check(IR,obj,"eq",target)["object_offset"]]^=1
            self.assertEqual(s.check(IR,bytes(m),"alt",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"eq",target))
    def test_flags_and_literal_decode_independent_oracle(self):
        for n,(op,yes,no) in OPS.items():
            arm=OBJECTS[s.ARM];x64=OBJECTS[s.X64]
            ac=s.check(IR,arm,n,s.ARM)["object_offset"];xc=s.check(IR,x64,n,s.X64)["object_offset"]
            def word(i):return int.from_bytes(arm[ac+4*i:ac+4*i+4],"little")
            def imm(i):return (word(i)>>5)&65535
            # Decode literal effects from actual words according to shape,
            # independent of the verifier's expected-byte generator.
            if n in ("ge","gt","p2","p3","p4","p5","zero"):
                cond=((word(2)>>12)&15)^1
                shift=0 if ARM_SIZES[n]==20 else 64-((word(3)>>16)&63)
                if shift:self.assertEqual((word(3)>>10)&63,31)
                ay,an=1<<shift,0
            elif n in ("le","ne"):
                cond=((word(3)>>12)&15)^1; ay,an=imm(1)+1,imm(1)
            elif n in ("lt","top"):
                cond=(word(3)>>12)&15
                rn=(word(3)>>5)&31;rm=(word(3)>>16)&31
                registers={8:imm(1),31:0};ay,an=registers[rn],registers[rm]
            else:
                cond=(word(3)>>12)&15;ay,an=imm(2),imm(1)
            xy=int.from_bytes(x64[xc+8:xc+12],"little");xn=int.from_bytes(x64[xc+18:xc+22],"little")
            jcc=x64[xc+3]
            for a,b in itertools.product(VALUES,repeat=2):
                v=(a-b)&((1<<64)-1);N=bool(v>>63);Z=v==0;V=((a<0)!=(b<0)) and (N!=(a<0))
                af={0:Z,1:not Z,10:N==V,11:N!=V,12:not Z and N==V,13:Z or N!=V}[cond]
                xf={0x75:not Z,0x74:Z,0x7c:N!=V,0x7d:N==V,0x7e:Z or N!=V,0x7f:not Z and N==V}[jcc]
                self.assertEqual((ay if af else an,xn if xf else xy),(yes if op(a,b) else no,)*2)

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-zero-descending-select")
                    self.assertFalse(r["certified"]);self.assertIsNone(r["certificate"])
                    self.assertEqual(r["levels"]["L5"]["status"],"VERIFIED",r)
    @unittest.skipUnless(CC and platform.system()=="Linux" and platform.machine()=="x86_64","actual native Linux x64")
    def test_native_x64_vm_and_independent_oracle(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);obj=p/"a.o";obj.write_bytes(OBJECTS[s.X64]);ir=p/"a.durir";ir.write_bytes(IR);driver=p/"driver.c";exe=p/"driver"
            driver.write_text("#include <stdint.h>\n#include <stdio.h>\n#include <inttypes.h>\n"+
                "\n".join(f"extern int dur8_{n}(int64_t,int64_t,int64_t*);" for n in OPS)+
                "\nint main(void){int i;int64_t a,b,o;while(scanf(\"%d %\" SCNd64 \" %\" SCNd64,&i,&a,&b)==3){int status;switch(i){"+
                "".join(f"case {i}:status=dur8_{n}(a,b,&o);break;" for i,n in enumerate(OPS))+
                "default:return 1;}printf(\"%d %\" PRId64 \"\\n\",status,o);}return 0;}")
            subprocess.run([CC,"-std=c11","-O2",driver,obj,"-o",exe],check=True)
            vectors=[(i,n,a,b) for i,n in enumerate(OPS) for a,b in itertools.product(VALUES,repeat=2)]
            rows=subprocess.check_output([exe],input="".join(f"{i} {a} {b}\n" for i,n,a,b in vectors).encode()).decode().splitlines()
            self.assertEqual(len(rows),1053)
            for row,(_,n,a,b) in zip(rows,vectors):
                op,yes,no=OPS[n];expected=yes if op(a,b) else no
                self.assertEqual(row,f"0 {expected}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(expected)}))

if __name__=="__main__":unittest.main()
