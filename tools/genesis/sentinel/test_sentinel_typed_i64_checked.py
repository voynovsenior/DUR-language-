"""Exact direct checked typed IR8 native-machine leaf profiles (two targets)."""
import base64
import hashlib
import os
from pathlib import Path
import platform
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sentinel_typed_i64 as old_arm
import sentinel_typed_i64_elf as old_elf
import sentinel_typed_i64_checked as s
import verify_source

FIX = Path(__file__).parent / "fixtures"
SOURCE = (FIX / "typed-i64-checked.dur").read_bytes()
IR = (FIX / "typed-i64-checked.durir").read_bytes()
TARGETS = {
    "arm64-macos": ("macho", "ae22a20c7a3ffe045b11b88a7d6031b1f71974a6da66196744ff67f523ca21d4", s.ARM_PROFILE,
        {"leftshift": (392,44,"checked-shl"), "main": (436,16,"constant-zero-main"),
         "product": (452,36,"checked-mul"), "quotient": (488,48,"checked-div"),
         "remainder": (536,52,"checked-rem"), "rightshift": (588,36,"checked-shr")}),
    "x86_64-linux": ("elf", "b35f1d4ac98b13e5b5100ac56de51b09512a60896f891701b2b1f75112f78fd1", s.ELF_PROFILE,
        {"leftshift": (64,38,"checked-shl"), "main": (112,10,"constant-zero-main"),
         "product": (128,18,"checked-mul"), "quotient": (160,57,"checked-div"),
         "remainder": (224,57,"checked-rem"), "rightshift": (288,23,"checked-shr")}),
}
OBJECTS={target:base64.b64decode((FIX/f"typed-i64-checked.{spec[0]}.b64").read_bytes()) for target,spec in TARGETS.items()}


class TypedCheckedMachine(unittest.TestCase):
    def rejected(self, result):
        self.assertEqual(result["status"],"UNVERIFIED",result)
        self.assertNotIn("proof_kind",result)
        self.assertNotIn("checked_bytes",result)

    def test_exact_pinned_machine_intervals_and_old_profiles_unchanged(self):
        for target,(_,sha,profile,layout) in TARGETS.items():
            obj=OBJECTS[target];self.assertEqual(hashlib.sha256(obj).hexdigest(),sha)
            other=OBJECTS["x86_64-linux" if target=="arm64-macos" else "arm64-macos"]
            for name,(offset,size,kind) in layout.items():
                r=s.check(IR,obj,name,target,SOURCE)
                self.assertEqual((r["status"],r["profile"],r["proof_kind"],r["object_offset"],r["checked_bytes"]),
                                 ("VERIFIED_LEAF",profile,kind,offset,size),r)
                self.rejected(s.check(IR,other,name,target))
                self.rejected(old_arm.check(IR,obj,name) if target=="arm64-macos" else old_elf.check(IR,obj,name))
        self.rejected(s.check(IR,OBJECTS["x86_64-linux"],"product","x86_64-windows"))

    def test_all_3480_single_bit_mutations(self):
        count=0
        for target,(_,_,_,layout) in TARGETS.items():
            obj=OBJECTS[target]
            for name,(offset,size,_) in layout.items():
                for i in range(offset,offset+size):
                    for bit in range(8):
                        mutant=bytearray(obj);mutant[i]^=1<<bit
                        self.rejected(s.check(IR,bytes(mutant),name,target));count+=1
        self.assertEqual(count,3480)

    def test_all_15072_truncated_object_prefixes(self):
        count=0
        for target,(_,_,_,layout) in TARGETS.items():
            obj=OBJECTS[target]
            for name in layout:
                for n in range(len(obj)):
                    self.rejected(s.check(IR,obj[:n],name,target));count+=1
            self.rejected(s.check(IR,obj+b"\0","main",target))
        self.assertEqual(count,15072)

    def test_unsupported_ir_and_scope(self):
        mul=b"arg 0\narg 1\nmul\nret\nend"
        for target,(_,_,_,layout) in TARGETS.items():
            obj=OBJECTS[target]
            for mutant in [IR.replace(b"DURIR 8",b"DURIR 7",1), IR.replace(b"i64 a:i64 b:i64",b"bool a:bool b:bool",1),
                           IR.replace(b"a:i64 b:i64",b"a:i64 a:i64",1),IR.replace(b"fn product",b"fn sha256",1),
                           IR.replace(mul,b"arg 0\narg 1\nadd\nret\nend",1),IR.replace(mul,b"arg 0\narg 1\ndiv\nret\nend",1),
                           IR.replace(mul,b"arg 1\narg 0\nmul\nret\nend",1),IR.replace(mul,b"arg 0\narg 1\ncall 0\nret\nend",1),
                           IR.replace(mul,b"arg 0\narg 1\nmul\nret\nret\nend",1),IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n"]:
                self.assertNotEqual(mutant,IR);self.rejected(s.check(mutant,obj,"product",target))
            self.rejected(s.check(IR,obj,"unknown",target));self.rejected(s.check(IR,obj,"../product",target))
            mutant=bytearray(obj);mutant[layout["quotient"][0]]^=1
            self.assertEqual(s.check(IR,bytes(mutant),"product",target)["status"],"VERIFIED_LEAF")
            self.rejected(s.check(IR,bytes(mutant),"quotient",target))

    def test_metadata_wrong_arch_reloc_alias_size_overlap(self):
        obj=OBJECTS["arm64-macos"]
        for off in [0,4,8,12,16,20,24,28,32,36,64,80,96,104,120,136,144,152,156,160,164,168,184,200,216,224,232,236,240,244,248,264,268,272,276,280,284,288,292,296,300,304,308,312,316,320,324,328,332,336,340]:
            mutant=bytearray(obj);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"product","arm64-macos"))
        symoff,nsyms,stroff,_=struct.unpack_from("<4I",obj,296)
        for off in [obj.index(b"_dur8_product",stroff)+4,symoff+2*16+4,symoff+2*16+5]:
            mutant=bytearray(obj);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"product","arm64-macos"))
        self.assertEqual(nsyms,8)
        mutant=bytearray(obj);struct.pack_into("<Q",mutant,symoff+3*16+8,0);self.rejected(s.check(IR,bytes(mutant),"product","arm64-macos"))
        obj=OBJECTS["x86_64-linux"];shoff=struct.unpack_from("<Q",obj,40)[0]
        for off in [0,4,5,6,7,8,16,18,20,24,32,40,48,52,54,56,58,60,62]:
            mutant=bytearray(obj);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"product","x86_64-linux"))
        for sec in range(7):
            for off in (0,4,8,16,24,32,40,44,48,56):
                mutant=bytearray(obj);mutant[shoff+64*sec+off]^=1;self.rejected(s.check(IR,bytes(mutant),"product","x86_64-linux"))
        symoff=struct.unpack_from("<Q",obj,shoff+6*64+24)[0];relaoff=struct.unpack_from("<Q",obj,shoff+5*64+24)[0];stroff=struct.unpack_from("<Q",obj,shoff+1*64+24)[0]
        for off in [symoff+3*24+4,symoff+3*24+5,symoff+3*24+6,symoff+3*24+8,symoff+3*24+16,relaoff,relaoff+8,relaoff+16,obj.index(b"dur8_product",stroff)]:
            mutant=bytearray(obj);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"product","x86_64-linux"))
        for off,value,fmt in [(symoff+4*24+8,0,"Q"),(symoff+4*24+8,16,"Q"),(symoff+3*24+16,16,"Q"),(shoff+5*64+44,2,"I")]:
            mutant=bytearray(obj);struct.pack_into("<"+fmt,mutant,off,value);self.rejected(s.check(IR,bytes(mutant),"product","x86_64-linux"))

    def test_source_replay_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src,ir,obj=(root/n for n in ("s.dur","s.durir","s.o"));src.write_bytes(SOURCE);ir.write_bytes(IR);obj.write_bytes(OBJECTS["arm64-macos"])
            self.rejected(s.check_files(ir,obj,"product","arm64-macos",source_path=src))
            self.rejected(s.check_files(ir,obj,"product","arm64-macos",dur=root/"missing"))
            compiler=root/"trusted-mock";compiler.write_bytes(b"not executed in mocked test\n");compiler.chmod(0o700)
            with patch.object(verify_source,"lower_snapshot",return_value=IR) as replay:
                r=s.check_files(ir,obj,"product","arm64-macos",source_path=src,dur=compiler)
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True));replay.assert_called_once_with(compiler.read_bytes(),SOURCE,typed=True)
            with patch.object(verify_source,"lower_snapshot",return_value=b"other"):
                r=s.check_files(ir,obj,"product","arm64-macos",source_path=src,dur=compiler)
                self.assertEqual((r["status"],r["source_ir_match"]),("SOURCE_IR_MISMATCH",False))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR") and os.environ.get("GENESIS_SENTINEL_LLC"),
                         "set GENESIS_SENTINEL_DUR and GENESIS_SENTINEL_LLC for actual LLVM19 regeneration")
    def test_actual_compiler_and_llvm19_regeneration_both_targets(self):
        dur=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True);llc=Path(os.environ["GENESIS_SENTINEL_LLC"]).resolve(strict=True)
        self.assertIn(b"LLVM version 19",subprocess.check_output([llc,"--version"]))
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src,ir=(root/n for n in ("s.dur","s.durir"));src.write_bytes(SOURCE)
            ir.write_bytes(subprocess.check_output([dur,"typed","ir",src]));self.assertEqual(ir.read_bytes(),IR)
            for target,(_,_,_,layout) in TARGETS.items():
                llvm,obj=(root/n for n in (target+".ll",target+".o"));llvm.write_bytes(subprocess.check_output([dur,"typed","llvm",src,"--target",target]));subprocess.run([llc,"-filetype=obj","-O2",llvm,"-o",obj],check=True);self.assertEqual(obj.read_bytes(),OBJECTS[target])
                for name in layout:
                    r=s.check_files(ir,obj,name,target,source_path=src,dur=dur);self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True),r)
            src.write_bytes(SOURCE.replace(b"return a * b;",b"return a + b;"))
            self.assertEqual(s.check_files(ir,root/"arm64-macos.o","product","arm64-macos",source_path=src,dur=dur)["status"],"SOURCE_IR_MISMATCH")

    @unittest.skipUnless(platform.system()=="Linux" and platform.machine() in ("x86_64","AMD64") and os.environ.get("GENESIS_SENTINEL_CC"),
                         "set GENESIS_SENTINEL_CC on native Linux x86-64 for pinned trusted object execution")
    def test_native_sysv_pinned_fixture_checked_operations(self):
        # Execute only exact authored pinned fixture, never arbitrary object or mutation.
        obj_bytes=OBJECTS["x86_64-linux"];self.assertEqual(hashlib.sha256(obj_bytes).hexdigest(),TARGETS["x86_64-linux"][1])
        for name in TARGETS["x86_64-linux"][3]:self.assertEqual(s.check(IR,obj_bytes,name,"x86_64-linux")["status"],"VERIFIED_LEAF")
        driver=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
extern int32_t dur8_product(int64_t,int64_t,int64_t*),dur8_quotient(int64_t,int64_t,int64_t*),dur8_remainder(int64_t,int64_t,int64_t*),dur8_leftshift(int64_t,int64_t,int64_t*),dur8_rightshift(int64_t,int64_t,int64_t*),dur8_main(int64_t*);
struct guarded{uint64_t before;int64_t out;uint64_t after;};
static const int64_t marker=1234567;
static void check(int status,int bad,int64_t value,const struct guarded *p){assert(status==bad);assert(p->out==(bad?marker:value));assert(p->before==42&&p->after==99);}
int main(void){
  int64_t v[]={INT64_MIN,INT64_MIN+1,-65,-64,-7,-1,0,1,2,7,63,64,65,INT64_MAX};
  struct guarded p={42,marker,99};int count=0,bad,status;__int128 wide,den,q,r;int64_t expected;
  status=dur8_main(&p.out);check(status,0,0,&p);count++;
  for(unsigned i=0;i<sizeof v/sizeof v[0];++i)for(unsigned j=0;j<sizeof v/sizeof v[0];++j){int64_t a=v[i],b=v[j];
    wide=(__int128)a * (__int128)b;bad=wide<INT64_MIN||wide>INT64_MAX;expected=bad?0:(int64_t)wide;p.out=marker;status=dur8_product(a,b,&p.out);check(status,bad,expected,&p);count++;
    bad=b==0||(a==INT64_MIN&&b==-1);expected=bad?0:(a/b);p.out=marker;status=dur8_quotient(a,b,&p.out);check(status,bad,expected,&p);count++;
    expected=bad?0:(a%b);p.out=marker;status=dur8_remainder(a,b,&p.out);check(status,bad,expected,&p);count++;
    bad=b<0||b>63;expected=0;if(!bad){den=(__int128)1<<b;wide=(__int128)a*den;bad=wide<INT64_MIN||wide>INT64_MAX;if(!bad)expected=(int64_t)wide;}
    p.out=marker;status=dur8_leftshift(a,b,&p.out);check(status,bad,expected,&p);count++;
    bad=b<0||b>63;expected=0;if(!bad){den=(__int128)1<<b;q=(__int128)a/den;r=(__int128)a%den;if(r<0)--q;expected=(int64_t)q;}
    p.out=marker;status=dur8_rightshift(a,b,&p.out);check(status,bad,expected,&p);count++;
  }
  printf("%d\n",count);return 0;
}
'''
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);obj=root/"trusted.o";obj.write_bytes(obj_bytes);src=root/"driver.c";src.write_text(driver);exe=root/"test"
            subprocess.run([os.environ["GENESIS_SENTINEL_CC"],"-std=c11","-O2","-Wall","-Wextra","-Werror",src,obj,"-o",exe],check=True)
            self.assertEqual(subprocess.check_output([exe],timeout=10),b"981\n")


if __name__ == "__main__":
    unittest.main()
