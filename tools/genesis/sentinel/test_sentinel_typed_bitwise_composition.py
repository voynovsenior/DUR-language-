"""Actual LLVM19 bitwise composition leaves and strict negative controls."""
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

import sentinel_typed_bitwise_composition as s
import sentinel_typed_report as report

F=Path(__file__).parent/"fixtures"
SRC=(F/"typed-bitwise-composition.dur").read_bytes()
IR=(F/"typed-bitwise-composition.durir").read_bytes()
OBJECTS={s.ARM:base64.b64decode((F/"typed-bitwise-composition.macho.b64").read_bytes()),
         s.X64:base64.b64decode((F/"typed-bitwise-composition.elf.b64").read_bytes())}
HASH={s.ARM:"04e7fbe71c8821259907aa8a3471cb04838e3df2737b9922e09c29b6226bab35",
      s.X64:"960c94b1f7201afaa4cb412d1519c4537d61f7a9ef6454c9f98f1d56ce5f1139"}
OPS={"f":lambda a,b:(a&b)^b,"g":lambda a,b:(a|b)^a,"h":lambda a,b:(~a)&b,
     "i":lambda a,b:(~a)|b,"j":lambda a,b:~(a^b),"k":lambda a,b:~(a|b),"l":lambda a,b:~(a&b)}
ARM_SIZES={"f":16,"g":20,"h":16,"i":16,"j":16,"k":20,"l":20}
VM=os.getenv("GENESIS_SENTINEL_DUR");LLC=os.getenv("GENESIS_SENTINEL_LLC");CC=os.getenv("GENESIS_SENTINEL_CC")
VALUES=(-2**63,-2**63+1,-0x5555555555555555,-0x3333333333333333,-2,-1,0,1,2,0x3333333333333333,0x5555555555555555,2**63-2,2**63-1)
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
                size=ARM_SIZES[n] if target==s.ARM else 12
                off=392+sum(ARM_SIZES[x] for x in list(OPS)[:i]) if target==s.ARM else 64+16*i
                self.assertEqual((r["status"],r["object_offset"],r["checked_bytes"]),("VERIFIED_LEAF",off,size),r)
                self.refused(s.check(IR,other,n,target))
                for j,bit in itertools.product(range(off,off+size),range(8)):
                    m=bytearray(obj);m[j]^=1<<bit
                    self.refused(s.check(IR,bytes(m),n,target));count+=1
        self.assertEqual(count,1664)
    def test_canonical_ir_and_complete_metadata_refusals(self):
        variants=(IR.replace(b"bitand\narg 1\nbitxor",b"bitand\narg 0\nbitxor",1),
                  IR.replace(b"bitand\narg 1\nbitxor",b"bitor\narg 1\nbitxor",1),
                  IR.replace(b"bitand\narg 1\nbitxor",b"bitand\narg 1\nadd",1),
                  IR.replace(b"arg 0\narg 1",b"arg 1\narg 0",1),
                  IR.replace(b"i64 a:i64 b:i64",b"i64 a:i64 a:i64",1),
                  IR.replace(b"i64 a:i64 b:i64",b"bool a:i64 b:i64",1),
                  IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n")
        for target,obj in OBJECTS.items():
            for ir in variants:
                self.assertNotEqual(ir,IR);self.refused(s.check(ir,obj,"f",target))
            for n in range(len(obj)):self.refused(s.check(IR,obj[:n],"f",target))
            self.refused(s.check(IR,obj+b"\0","f",target))
            self.refused(s.check(IR,obj,"main",target))
            self.refused(s.check(IR,obj,"unknown",target))
            m=bytearray(obj);m[(392+16 if target==s.ARM else 80)]^=1
            self.assertEqual(s.check(IR,bytes(m),"f",target)["status"],"VERIFIED_LEAF")
            self.refused(s.check(IR,bytes(m),"g",target))
    def test_four_row_independent_oracle_and_false_template_mapping(self):
        for target,obj in OBJECTS.items():
            for n,op in OPS.items():
                r=s.check(IR,obj,n,target)
                self.assertEqual(r["bit_truth_table"],[op(a,b)&1 for a,b in itertools.product((0,1),repeat=2)])
            # A hypothetical template mapping defect: swap AND-XOR code
            # with OR-NOT code of identical extent, and mutate actual
            # object to that exact wrong template. Exact-byte check alone
            # would pass, but independently decoded truth table must fail.
            _,expressions=s.parse(IR,"f",target)
            f=expressions["f"];i=expressions["i"]
            fkind,_,_=s.SHAPES[f];_,ac,xc=s.SHAPES[i]
            offset=s.check(IR,obj,"f",target)["object_offset"]
            other=s.check(IR,obj,"i",target)["object_offset"]
            size=s.check(IR,obj,"f",target)["checked_bytes"]
            m=bytearray(obj);m[offset:offset+size]=obj[other:other+size]
            with patch.dict(s.SHAPES,{f:(fkind,ac,xc)}):
                r=s.check(IR,bytes(m),"f",target)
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
                        function=n,object_path=obj,machine_profile=("arm64" if target==s.ARM else "x86")+"-i64-bitwise-composition")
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
            self.assertEqual(len(rows),1183)
            for row,(_,n,a,b) in zip(rows,vectors):
                expected=OPS[n](a,b)
                self.assertEqual(row,f"0 {expected}")
                vm=json.loads(subprocess.check_output([VM,"typed","run",ir,"--function",n,"--arg",str(a),"--arg",str(b)]))
                self.assertEqual((vm["outcome"],vm["value"]),("returned",{"int":str(expected)}))

if __name__=="__main__":unittest.main()
