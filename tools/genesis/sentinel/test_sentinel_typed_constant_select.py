"""Actual LLVM19 constant-return conditional leaves, strict negative controls."""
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

import sentinel_typed_constant_select as s
import sentinel_typed_report as report

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-constant-select.dur").read_bytes()
IR=(F/"typed-constant-select.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-constant-select.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-constant-select.elf.b64").read_bytes())}
HASH={s.ARM:"3107bbe9325260f8455443d016413aad17a2d04bea86175019e6e3d7bed2029e",
      s.X64:"4334ef09469739ecb4b0111c4f951f21d6aaef3c7e875892271976e4b968fca7"}
OPS={"adj":(operator.le,65534,65535),"alt":(operator.gt,32768,50000),"eq":(operator.eq,7,42),
     "ge":(operator.ge,128,200),"gt":(operator.gt,1,2),"le":(operator.le,3,65535),
     "lt":(operator.lt,2,5),"ne":(operator.ne,8,26)}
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
                size=(24 if no==yes+1 else 28) if target==s.ARM else 25
                self.assertEqual((r["status"],r["checked_bytes"]),("VERIFIED_LEAF",size),r)
                self.refused(s.check(IR,other,n,target));off=r["object_offset"]
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,3328)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"brfalse 6",b"brfalse 5",1),IR.replace(b"brfalse 6",b"brfalse 7",1),
                  IR.replace(b"const 65534\nret\nconst 65535\nret",b"const 65535\nret\nconst 65534\nret",1),
                  IR.replace(b"const 65534",b"const 65535",1),IR.replace(b"const 65535",b"const 65536",1),
                  IR.replace(b"const 65534",b"const 0",1),IR.replace(b"const 65534",b"const -1",1),
                  IR.replace(b"const 65534",b"const 065534",1),IR.replace(b"const 65534",b"arg 0",1),
                  IR.replace(b"\nle\n",b"\nlt\n",1),IR.replace(b"const 65534",b"const 65533",1),
                  IR.replace(b"i64 a:i64 b:i64",b"i64 a:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64",b"bool a:i64 b:i64",1),
                  IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:self.refused(s.check(ir,obj,"adj",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"adj",target))
            self.refused(s.check(IR,obj+b"\0","adj",target));self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[s.check(IR,obj,"alt",target)["object_offset"]]^=1
            self.assertEqual(s.check(IR,bytes(m),"adj",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"alt",target))
    def test_flags_and_literal_decode_independent_oracle(self):
        for n,(op,yes,no) in OPS.items():
            arm=OBJECTS[s.ARM];x64=OBJECTS[s.X64]
            ac=s.check(IR,arm,n,s.ARM)["object_offset"];xc=s.check(IR,x64,n,s.X64)["object_offset"]
            w8=(int.from_bytes(arm[ac+4:ac+8],"little")>>5)&65535
            cond=(int.from_bytes(arm[ac+12:ac+16],"little")>>12)&15
            if no==yes+1:ay,an=w8,w8+1
            else:
                ay,an=(int.from_bytes(arm[ac+8:ac+12],"little")>>5)&65535,w8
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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-constant-select")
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
            self.assertEqual(len(rows),648)
            for row,(_,n,a,b) in zip(rows,vectors):
                op,yes,no=OPS[n];expected=yes if op(a,b) else no
                self.assertEqual(row,f"0 {expected}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(expected)}))

if __name__=="__main__":unittest.main()
