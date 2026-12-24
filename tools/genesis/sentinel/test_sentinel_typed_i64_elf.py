"""Exact x86-64 ELF leaf proof and rejection controls; only pinned trusted fixture executed."""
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

import sentinel_typed_i64 as arm
import sentinel_typed_i64_elf as s
import verify_source

FIX = Path(__file__).parent / "fixtures"
SOURCE = (FIX / "typed-i64-leaves.dur").read_bytes()
IR = (FIX / "typed-i64-leaves.durir").read_bytes()
OBJ = base64.b64decode((FIX / "typed-i64-leaves.elf.b64").read_bytes())
HASH = "03c756b17050c464d678ceabf562216ea010f2115f29b9e8ef606714edb62416"
LAYOUT = {
    "add": (64, 17, "checked-add"), "andbits": (96, 9, "total-bitand"),
    "arg0": (112, 6, "copy-arg0"), "arg1": (128, 6, "copy-arg1"),
    "constant": (144, 10, "constant"), "main": (160, 10, "constant"),
    "neg": (176, 17, "checked-neg"), "notbits": (208, 9, "total-bitnot"),
    "orbits": (224, 9, "total-bitor"), "sub": (240, 17, "checked-sub"),
    "xorbits": (272, 9, "total-bitxor"),
}


class TypedI64Elf(unittest.TestCase):
    def rejected(self, result):
        self.assertEqual(result["status"], "UNVERIFIED", result)
        self.assertNotIn("proof_kind", result)
        self.assertNotIn("checked_bytes", result)

    def test_exact_pinned_object_and_cross_arch_refusal(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(), HASH)
        mach = base64.b64decode((FIX / "typed-i64-leaves.macho.b64").read_bytes())
        for name,(offset,size,kind) in LAYOUT.items():
            r=s.check(IR,OBJ,name,SOURCE)
            self.assertEqual((r["status"],r["profile"],r["symbol"],r["proof_kind"],r["object_offset"],r["checked_bytes"]),
                             ("VERIFIED_LEAF",s.PROFILE,"dur8_"+name,kind,offset,size),r)
            self.assertEqual(r["object_sha256"],HASH)
            self.rejected(s.check(IR,mach,name))
            self.rejected(arm.check(IR,OBJ,name))

    def test_all_952_selected_instruction_single_bit_mutations(self):
        count=0
        for name,(offset,size,_) in LAYOUT.items():
            for i in range(offset,offset+size):
                for bit in range(8):
                    mutant=bytearray(OBJ);mutant[i]^=1<<bit
                    self.rejected(s.check(IR,bytes(mutant),name));count+=1
        self.assertEqual(count,952)

    def test_all_19536_truncated_prefixes(self):
        for name in LAYOUT:
            for n in range(len(OBJ)):
                self.rejected(s.check(IR,OBJ[:n],name))
        self.rejected(s.check(IR,OBJ+b"\0","add"))

    def test_elf_metadata_wrong_arch_reloc_alias_size_overlap(self):
        # ELF header and all relevant fixed-size section-header fields.
        shoff=struct.unpack_from("<Q",OBJ,40)[0]
        for off in [0,4,5,6,7,8,16,18,20,24,32,40,48,52,54,56,58,60,62]:
            mutant=bytearray(OBJ);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"add"))
        for sec in range(7):
            for off in (0,4,8,16,24,32,40,44,48,56):
                mutant=bytearray(OBJ);mutant[shoff+64*sec+off]^=1
                self.rejected(s.check(IR,bytes(mutant),"add"))
        symoff=struct.unpack_from("<Q",OBJ,shoff+6*64+24)[0]
        relaoff=struct.unpack_from("<Q",OBJ,shoff+5*64+24)[0]
        stroff=struct.unpack_from("<Q",OBJ,shoff+1*64+24)[0]
        for off in [symoff+3*24+4,symoff+3*24+5,symoff+3*24+6,symoff+3*24+8,
                    symoff+3*24+16,relaoff,relaoff+8,relaoff+16,OBJ.index(b"dur8_add",stroff)]:
            mutant=bytearray(OBJ);mutant[off]^=1;self.rejected(s.check(IR,bytes(mutant),"add"))
        # Explicit alias, overlap, symbol shortening, relocation target text.
        for off,value,fmt in [(symoff+4*24+8,0,"Q"),(symoff+4*24+8,16,"Q"),
                              (symoff+3*24+16,16,"Q"),(shoff+5*64+44,2,"I")]:
            mutant=bytearray(OBJ);struct.pack_into("<"+fmt,mutant,off,value)
            self.rejected(s.check(IR,bytes(mutant),"add"))

    def test_unsupported_ir_and_selected_scope(self):
        add=b"arg 0\narg 1\nadd\nret\nend"
        for mutant in [IR.replace(b"DURIR 8",b"DURIR 7",1), IR.replace(b"i64 a:i64 b:i64",b"bool a:bool b:bool",1),
                       IR.replace(add,b"arg 0\narg 1\nsub\nret\nend",1),
                       IR.replace(add,b"arg 0\narg 1\nmul\nret\nend",1),
                       IR.replace(add,b"arg 0\narg 1\ncall 0\nret\nend",1),
                       IR.replace(add,b"arg 0\narg 1\nadd\nret\nret\nend",1),
                       IR.replace(b"const 0\nret",b"const 1\nret",1),IR[:-1],IR+b"\n"]:
            self.assertNotEqual(mutant,IR);self.rejected(s.check(mutant,OBJ,"add"))
        self.rejected(s.check(IR.replace(b"const 42",b"const 43"),OBJ,"constant"))
        self.rejected(s.check(IR,OBJ,"unknown"));self.rejected(s.check(IR,OBJ,"../add"))
        # Another function's bytes are intentionally outside selected scope.
        mutant=bytearray(OBJ);mutant[LAYOUT["sub"][0]]^=1
        self.assertEqual(s.check(IR,bytes(mutant),"add")["status"],"VERIFIED_LEAF")
        self.rejected(s.check(IR,bytes(mutant),"sub"))
        # Alignment gap is not part of either selected function's proof.
        mutant=bytearray(OBJ);mutant[64+17]^=1
        self.assertEqual(s.check(IR,bytes(mutant),"add")["status"],"VERIFIED_LEAF")

    def test_source_replay_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src,ir,obj=(root/n for n in ("s.dur","s.durir","s.o"))
            src.write_bytes(SOURCE);ir.write_bytes(IR);obj.write_bytes(OBJ)
            self.rejected(s.check_files(ir,obj,"add",source_path=src))
            self.rejected(s.check_files(ir,obj,"add",dur=root/"missing"))
            compiler=root/"trusted-mock";compiler.write_bytes(b"not executed in mocked test\n");compiler.chmod(0o700)
            with patch.object(verify_source,"lower_snapshot",return_value=IR) as replay:
                r=s.check_files(ir,obj,"add",source_path=src,dur=compiler)
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True));replay.assert_called_once_with(compiler.read_bytes(),SOURCE,typed=True)
            with patch.object(verify_source,"lower_snapshot",return_value=b"other"):
                r=s.check_files(ir,obj,"add",source_path=src,dur=compiler)
                self.assertEqual((r["status"],r["source_ir_match"]),("SOURCE_IR_MISMATCH",False))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR") and os.environ.get("GENESIS_SENTINEL_LLC"),
                         "set GENESIS_SENTINEL_DUR and GENESIS_SENTINEL_LLC for actual LLVM19 regeneration")
    def test_actual_compiler_and_llvm19_regeneration(self):
        dur=Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True);llc=Path(os.environ["GENESIS_SENTINEL_LLC"]).resolve(strict=True)
        self.assertIn(b"LLVM version 19",subprocess.check_output([llc,"--version"]))
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src,ir,llvm,obj=(root/n for n in ("s.dur","s.durir","s.ll","s.o"));src.write_bytes(SOURCE)
            ir.write_bytes(subprocess.check_output([dur,"typed","ir",src]));self.assertEqual(ir.read_bytes(),IR)
            llvm.write_bytes(subprocess.check_output([dur,"typed","llvm",src,"--target","x86_64-linux"]))
            subprocess.run([llc,"-filetype=obj","-O2",llvm,"-o",obj],check=True);self.assertEqual(obj.read_bytes(),OBJ)
            for name in LAYOUT:
                r=s.check_files(ir,obj,name,source_path=src,dur=dur)
                self.assertEqual((r["status"],r["source_ir_match"]),("VERIFIED_LEAF",True),r)
            src.write_bytes(SOURCE.replace(b"return 42;",b"return 43;"))
            self.assertEqual(s.check_files(ir,obj,"constant",source_path=src,dur=dur)["status"],"SOURCE_IR_MISMATCH")

    @unittest.skipUnless(platform.system()=="Linux" and platform.machine() in ("x86_64","AMD64") and os.environ.get("GENESIS_SENTINEL_CC"),
                         "set GENESIS_SENTINEL_CC on native Linux x86-64 for pinned trusted object execution")
    def test_native_sysv_pinned_fixture_abi_and_trap_no_store(self):
        # This is deliberately separate from proof. Only this exact pinned
        # authored object (never an arbitrary user input or mutation) is run.
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(),HASH)
        for name in LAYOUT:self.assertEqual(s.check(IR,OBJ,name)["status"],"VERIFIED_LEAF")
        driver=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern int32_t dur8_add(int64_t,int64_t,int64_t*),dur8_sub(int64_t,int64_t,int64_t*),dur8_neg(int64_t,int64_t*);
extern int32_t dur8_andbits(int64_t,int64_t,int64_t*),dur8_orbits(int64_t,int64_t,int64_t*),dur8_xorbits(int64_t,int64_t,int64_t*),dur8_notbits(int64_t,int64_t*);
extern int32_t dur8_arg0(int64_t,int64_t*),dur8_arg1(int64_t,int64_t,int64_t*),dur8_constant(int64_t*),dur8_main(int64_t*);
static uint64_t bits(int64_t x){uint64_t u;memcpy(&u,&x,sizeof u);return u;}
int main(void){
  int64_t sources[]={INT64_MIN,-7,-1,0,1,7,INT64_MAX};
  const int64_t guard=1234567;int64_t out,expected;int count=0;
  out=guard;assert(dur8_constant(&out)==0&&out==42);count++;
  out=guard;assert(dur8_main(&out)==0&&out==0);count++;
  for(unsigned i=0;i<sizeof sources/sizeof sources[0];++i){int64_t x=sources[i];
    out=guard;assert(dur8_arg0(x,&out)==0&&out==x);count++;
    out=guard;assert(dur8_notbits(x,&out)==0&&bits(out)==~bits(x));count++;
    out=guard;if(x==INT64_MIN){assert(dur8_neg(x,&out)==1&&out==guard);}else{assert(dur8_neg(x,&out)==0&&out==-x);}count++;
    for(unsigned j=0;j<sizeof sources/sizeof sources[0];++j){int64_t y=sources[j];
      out=guard;assert(dur8_arg1(x,y,&out)==0&&out==y);count++;
      out=guard;assert(dur8_andbits(x,y,&out)==0&&bits(out)==(bits(x)&bits(y)));count++;
      out=guard;assert(dur8_orbits(x,y,&out)==0&&bits(out)==(bits(x)|bits(y)));count++;
      out=guard;assert(dur8_xorbits(x,y,&out)==0&&bits(out)==(bits(x)^bits(y)));count++;
      out=guard;int bad=__builtin_add_overflow(x,y,&expected);assert(dur8_add(x,y,&out)==bad&&out==(bad?guard:expected));count++;
      out=guard;bad=__builtin_sub_overflow(x,y,&expected);assert(dur8_sub(x,y,&out)==bad&&out==(bad?guard:expected));count++;
    }
  }
  printf("%d\n",count);return 0;
}
'''
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);obj=root/"trusted.o";obj.write_bytes(OBJ);source=root/"driver.c";source.write_text(driver);exe=root/"test"
            subprocess.run([os.environ["GENESIS_SENTINEL_CC"],"-std=c11","-O2","-Wall","-Wextra","-Werror",source,obj,"-o",exe],check=True)
            result=subprocess.check_output([exe],timeout=10)
            self.assertEqual(result,b"317\n")


if __name__ == "__main__":
    unittest.main()
