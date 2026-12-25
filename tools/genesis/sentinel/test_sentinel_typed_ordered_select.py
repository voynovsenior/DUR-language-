"""Actual LLVM19 ordered conditional leaves and strict negative controls."""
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

import sentinel_typed_ordered_select as s
import sentinel_typed_report as report

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-ordered-select.dur").read_bytes()
IR=(F/"typed-ordered-select.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-ordered-select.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-ordered-select.elf.b64").read_bytes())}
HASH={s.ARM:"f20ef66b1eb6f2995d31856025ee16651f5e8b03a623f941b3ffa0ebcba2d9bf",
      s.X64:"d13b33a640483be7a21a28c99c832d705b1e243073fa2ffa9a6b2f51cf3a5487"}
OPS={"ge":operator.ge,"gt":operator.gt,"le":operator.le,"lt":operator.lt}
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
            for i,n in enumerate(OPS):
                r=s.check(IR,obj,n,target)
                size=20 if target==s.ARM else 17
                off=392+20*i if target==s.ARM else 64+32*i
                self.assertEqual((r["status"],r["object_offset"],r["checked_bytes"]),("VERIFIED_LEAF",off,size),r)
                self.refused(s.check(IR,other,n,target))
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,1184)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"brfalse 6",b"brfalse 5",1),IR.replace(b"brfalse 6",b"brfalse 7",1),
                  IR.replace(b"arg 0\nret\narg 1\nret",b"arg 1\nret\narg 0\nret",1),
                  IR.replace(b"\nge\n",b"\neq\n",1),IR.replace(b"\nge\n",b"\nlt\n",1),
                  IR.replace(b"i64 a:i64 b:i64",b"i64 a:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64",b"bool a:i64 b:i64",1),
                  IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:self.refused(s.check(ir,obj,"ge",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"ge",target))
            self.refused(s.check(IR,obj+b"\0","ge",target))
            self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            # Other function's instruction bytes remain outside selected scope.
            m=bytearray(obj);m[(392+20 if target==s.ARM else 96)]^=1
            self.assertEqual(s.check(IR,bytes(m),"ge",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"gt",target))
    def test_abi_flags_oracle_for_all_signed_edges(self):
        # Independent arithmetic flags (64-bit subtraction) for all admitted
        # condition code meanings, using actual object bits, not an emulator.
        for n,op in OPS.items():
            arm=OBJECTS[s.ARM];x64=OBJECTS[s.X64]
            ac=s.check(IR,arm,n,s.ARM)["object_offset"];xc=s.check(IR,x64,n,s.X64)["object_offset"]
            cc=(int.from_bytes(arm[ac+4:ac+8],"little")>>12)&15
            jcc=x64[xc+3]
            for a,b in itertools.product(VALUES,repeat=2):
                v=(a-b)&((1<<64)-1); N=bool(v>>63); Z=v==0
                V=((a<0)!=(b<0)) and (N!=(a<0))
                af={10:N==V,11:N!=V,12:not Z and N==V,13:Z or N!=V}[cc]
                xf={0x7c:N!=V,0x7d:N==V,0x7e:Z or N!=V,0x7f:not Z and N==V}[jcc]
                self.assertEqual((a if af else b,b if xf else a),(a if op(a,b) else b,)*2)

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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-ordered-select")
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
            self.assertEqual(len(rows),324)
            for row,(_,n,a,b) in zip(rows,vectors):
                expected=a if OPS[n](a,b) else b
                self.assertEqual(row,f"0 {expected}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(expected)}))

if __name__=="__main__":unittest.main()
