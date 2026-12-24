"""Neither nested branches nor an entire IR4 module receive a Sentinel machine proof."""
import base64
import os
from pathlib import Path
import tempfile
import unittest

import sentinel
import verify_module
import verify_source

FIX = Path(__file__).parent / "fixtures"
SOURCE = b"int main(){if(1==1){if(2==2){return 42;}else{return 1;}}else{return 0;}}\n"
NESTED = b"""DURIR 4 i64-checked
fn main 14 69
const 1
const 1
eq
brfalse 12
const 2
const 2
eq
brfalse 10
const 42
ret
const 1
ret
const 0
ret
end
"""


class IR4Boundary(unittest.TestCase):
    def test_denies_even_with_legacy_proven_main_42(self):
        obj = base64.b64decode((FIX/"profile.macho.b64").read_bytes())
        # Both modules return 42 at main, but same result is not a machine proof.
        old = sentinel.check((FIX/"profile.durir").read_bytes(), obj, "main")
        self.assertEqual(old["status"], "VERIFIED_LEAF", old)
        new = sentinel.check(NESTED, obj, "main", SOURCE)
        self.assertEqual(new["status"], "UNVERIFIED", new)
        self.assertIn("IR profile",new["reason"])
        self.assertNotIn("checked_bytes",new)
        self.assertNotIn("proof_kind",new)

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"set GENESIS_SENTINEL_DUR for real lowering replay")
    def test_real_source_match_is_not_an_ir4_leaf_or_module_proof(self):
        compiler = Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            src,ir,obj=(wd/n for n in ("sample.dur","sample.durir","profile.o"))
            src.write_bytes(SOURCE)
            ir.write_bytes(NESTED)
            obj.write_bytes(base64.b64decode((FIX/"profile.macho.b64").read_bytes()))
            leaf = verify_source.replay(compiler,src,ir,obj,"main")
            self.assertEqual((leaf["source_ir_match"],leaf["status"]),(True,"UNVERIFIED"),leaf)
            mod = verify_module.verify_module(compiler,src,ir,obj)
            self.assertEqual((mod["source_ir_match"],mod["status"],mod["functions"]),(True,"UNVERIFIED",[]),mod)
            self.assertEqual(mod["counts"]["verified"],0)
