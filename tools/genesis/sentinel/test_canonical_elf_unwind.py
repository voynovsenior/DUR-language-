"""Canonical LLVM19 x64 metadata admission, not an unwind/link proof."""
import base64
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

import sentinel_typed_i64_elf as old
import sentinel_typed_bool_cmp_elf as compare
import sentinel_typed_i64_checked as checked
import sentinel_typed_bool_abi_elf as boolabi

F=Path(__file__).parent/"fixtures"
VM=os.getenv("GENESIS_SENTINEL_DUR")
LLC=os.getenv("GENESIS_SENTINEL_LLC")

def extent(blob,index):
    off=struct.unpack_from("<Q",blob,40)[0]+64*index
    return struct.unpack_from("<QQ",blob,off+24)

def mutations(blob, index):
    start,size=extent(blob,index)
    for off in range(start,start+size):
        for bit in range(8):
            mutant=bytearray(blob);mutant[off]^=1<<bit
            yield bytes(mutant)

class Metadata(unittest.TestCase):
    def test_pinned_odd_even_and_every_unwind_relocation_bit(self):
        cases=[
            ("typed-i64-leaves","add",old.check),
            ("typed-cmp","eqv",compare.check),
            ("typed-bool-abi","eqv",boolabi.check),
            ("typed-i64-checked","leftshift",lambda ir,obj,name:checked.check(ir,obj,name,"x86_64-linux")),
        ]
        for fixture,name,checker in cases:
            ir=(F/(fixture+".durir")).read_bytes();obj=base64.b64decode((F/(fixture+".elf.b64")).read_bytes())
            self.assertEqual(checker(ir,obj,name)["status"],"VERIFIED_LEAF")
            for section in (4,5):
                for mutant in mutations(obj,section):
                    r=checker(ir,mutant,name)
                    self.assertEqual(r["status"],"UNVERIFIED",r)
                    self.assertNotIn("proof_kind",r)
                    self.assertNotIn("checked_bytes",r)

@unittest.skipUnless(VM and LLC,"explicit actual compiler and LLVM required")
class Native(unittest.TestCase):
    def test_live_object_counts_both_parities(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            for family,definition,checker in [
                ("i64", "int f{n}(int x,int y){{return x+y;}}", old.check),
                ("compare","bool f{n}(int x,int y){{return x<y;}}",compare.check),
                ("boolabi","bool f{n}(bool x){{return !x;}}",boolabi.check),
                ("checked","int f{n}(int x,int y){{return x*y;}}",lambda ir,obj,name:checked.check(ir,obj,name,"x86_64-linux"))
            ]:
                for count in range(2,9):
                    with self.subTest(family=family,count=count):
                        src=p/"x.dur";obj=p/"x.o";ll=p/"x.ll"
                        src.write_text("\n".join(definition.format(n=n) for n in range(1,count))+"\nint main(){return 0;}\n")
                        ir=subprocess.check_output([VM,"typed","ir",src])
                        ll.write_bytes(subprocess.check_output([VM,"typed","llvm",src,"--target","x86_64-linux"]))
                        subprocess.run([LLC,"-O2","-filetype=obj",ll,"-o",obj],check=True)
                        blob=obj.read_bytes()
                        self.assertEqual(extent(blob,4)[1],old.align(24+20*count,8))
                        for n in range(1,count):
                            r=checker(ir,blob,f"f{n}")
                            self.assertEqual(r["status"],"VERIFIED_LEAF",r)
                        for section in (4,5):
                            start,size=extent(blob,section)
                            for k in (0,size-1):
                                mutant=bytearray(blob);mutant[start+k]^=1
                                self.assertEqual(checker(ir,bytes(mutant),"f1")["status"],"UNVERIFIED")

if __name__=="__main__":unittest.main()
