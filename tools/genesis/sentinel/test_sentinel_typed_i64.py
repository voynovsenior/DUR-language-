"""Independent exact IR8 all-i64 machine profile tests (never execute object)."""
import base64
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import sentinel
import sentinel_typed_i64 as s
import verify_source

FIX = Path(__file__).parent / "fixtures"
SOURCE = (FIX / "typed-i64-leaves.dur").read_bytes()
IR = (FIX / "typed-i64-leaves.durir").read_bytes()
OBJ = base64.b64decode((FIX / "typed-i64-leaves.macho.b64").read_bytes())
HASH = "69e7229ede0112f6fb86c917b46ac2dc6d35d281459c74894ef1a31e6d0ecde9"
LAYOUT = {
    "add": (392, 28, "checked-add"), "andbits": (420, 16, "total-bitand"),
    "arg0": (436, 16, "copy-arg0"), "arg1": (452, 12, "copy-arg1"),
    "constant": (464, 20, "constant"), "main": (484, 16, "constant"),
    "neg": (500, 28, "checked-neg"), "notbits": (528, 16, "total-bitnot"),
    "orbits": (544, 16, "total-bitor"), "sub": (560, 28, "checked-sub"),
    "xorbits": (588, 16, "total-bitxor"),
}


class TypedI64Machine(unittest.TestCase):
    def rejected(self, result):
        self.assertEqual(result["status"], "UNVERIFIED", result)
        self.assertNotIn("proof_kind", result)
        self.assertNotIn("checked_bytes", result)

    def test_pinned_machine_leaf_intervals(self):
        self.assertEqual(hashlib.sha256(OBJ).hexdigest(), HASH)
        for name, (offset, size, kind) in LAYOUT.items():
            r = s.check(IR, OBJ, name, SOURCE)
            self.assertEqual((r["status"], r["profile"], r["symbol"], r["proof_kind"],
                              r["object_offset"], r["checked_bytes"]),
                             ("VERIFIED_LEAF", s.PROFILE, "_dur8_"+name, kind, offset, size), r)
            self.assertEqual(r["object_sha256"], HASH)
            self.assertEqual(r["source_sha256"], hashlib.sha256(SOURCE).hexdigest())

    def test_all_1696_single_bit_mutations_in_selected_machine_intervals(self):
        count = 0
        for name, (offset, size, _) in LAYOUT.items():
            for i in range(offset, offset+size):
                for bit in range(8):
                    mutant = bytearray(OBJ)
                    mutant[i] ^= 1 << bit
                    self.rejected(s.check(IR, bytes(mutant), name))
                    count += 1
        self.assertEqual(count, 1696)

    def test_every_truncated_object_prefix(self):
        for name in LAYOUT:
            for n in range(len(OBJ)):
                self.rejected(s.check(IR, OBJ[:n], name))
        self.rejected(s.check(IR, OBJ+b"\0", "add"))

    def test_unsupported_ir_and_wrong_symbol(self):
        add = b"arg 0\narg 1\nadd\nret\nend"
        for mutant in [
            IR.replace(b"DURIR 8", b"DURIR 7", 1),
            IR.replace(b"i64 a:i64 b:i64", b"bool a:bool b:bool", 1),
            IR.replace(b"a:i64 b:i64", b"a:i64 a:i64", 1),
            IR.replace(b"a:i64 b:i64", b"a:i64 b:i64 c:i64", 1),
            IR.replace(b"fn add", b"fn return", 1),
            IR.replace(b"fn add", b"fn sha256", 1),
            IR.replace(b"fn add 31", b"fn add 031", 1),
            IR.replace(add, b"arg 0\narg 1\nmul\nret\nend", 1),
            IR.replace(add, b"arg 0\narg 1\nsub\nret\nend", 1),
            IR.replace(add, b"arg 0\narg 1\nadd\nend", 1),
            IR.replace(add, b"arg 0\narg 1\nadd\nret\nret\nend", 1),
            IR.replace(add, b"arg 0\narg 1\ncall 0\nret\nend", 1),
            IR.replace(add, b"arg 0\narg 1\nbrfalse 4\nret\nend", 1),
            IR.replace(add, b"arg 1\narg 0\nadd\nret\nend", 1),
            IR.replace(b"const 0\nret", b"const 1\nret", 1),
            IR[:-1], IR+b"\n", b"\xff"+IR,
        ]:
            self.assertNotEqual(mutant, IR)
            self.rejected(s.check(mutant, OBJ, "add"))
        self.rejected(s.check(IR.replace(b"const 42", b"const 43", 1), OBJ, "constant"))
        self.rejected(s.check(IR.replace(b"const 42", b"const -1", 1), OBJ, "constant"))
        self.rejected(s.check(IR.replace(b"const 42", b"const 65536", 1), OBJ, "constant"))
        self.rejected(s.check(IR, OBJ, "unknown"))
        self.rejected(s.check(IR, OBJ, "../add"))

    def test_object_metadata_refuses_wrong_arch_alias_relocation_overlap(self):
        # Individually alter critical fixed layout fields, none are proof bytes.
        for offset in [0,4,8,12,16,20,24,28,32,36,64,80,96,104,120,136,144,
                       152,156,160,164,168,184,200,216,224,232,236,240,244,248,
                       264,268,272,276,280,284,288,292,296,300,304,308,312,316,320,324,328,332,336,340]:
            mutant = bytearray(OBJ)
            mutant[offset] ^= 1
            self.rejected(s.check(IR, bytes(mutant), "add"))
        symoff, nsyms, stroff, _ = struct.unpack_from("<4I", OBJ, 296)
        # Change a namespace byte, duplicate symbol address, external linkage,
        # and a selected-entry address that would shorten a different symbol.
        for offset in [OBJ.index(b"_dur8_add", stroff)+4, symoff+2*16+4, symoff+2*16+5]:
            mutant = bytearray(OBJ); mutant[offset] ^= 1
            self.rejected(s.check(IR, bytes(mutant), "add"))
        mutant = bytearray(OBJ)
        struct.pack_into("<Q", mutant, symoff+3*16+8, 0)
        self.rejected(s.check(IR, bytes(mutant), "add"))
        self.assertEqual(nsyms, len(LAYOUT)+2)

    def test_source_replay_controls(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src, ir, obj = (root / n for n in ("s.dur", "s.durir", "s.o"))
            src.write_bytes(SOURCE); ir.write_bytes(IR); obj.write_bytes(OBJ)
            self.rejected(s.check_files(ir, obj, "add", source_path=src))
            self.rejected(s.check_files(ir, obj, "add", dur=root / "missing"))
            self.rejected(s.check_files(ir, obj, "add", source_path=src, dur=root / "missing"))
            compiler = root / "trusted-mock"
            compiler.write_bytes(b"not executed by mocked replay\n")
            compiler.chmod(0o700)
            with patch.object(verify_source, "lower_snapshot", return_value=IR) as replay:
                r = s.check_files(ir, obj, "add", source_path=src, dur=compiler)
                self.assertEqual((r["status"], r["source_ir_match"]), ("VERIFIED_LEAF", True))
                replay.assert_called_once_with(compiler.read_bytes(), SOURCE, typed=True)
            with patch.object(verify_source, "lower_snapshot", return_value=b"other"):
                r = s.check_files(ir, obj, "add", source_path=src, dur=compiler)
                self.assertEqual((r["status"], r["source_ir_match"]), ("SOURCE_IR_MISMATCH", False))
            self.assertEqual((src.read_bytes(), ir.read_bytes(), obj.read_bytes()), (SOURCE, IR, OBJ))

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR") and os.environ.get("GENESIS_SENTINEL_LLC"),
                         "set GENESIS_SENTINEL_DUR and GENESIS_SENTINEL_LLC for actual LLVM19 regeneration")
    def test_actual_compiler_and_llvm19_regeneration(self):
        dur = Path(os.environ["GENESIS_SENTINEL_DUR"]).resolve(strict=True)
        llc = Path(os.environ["GENESIS_SENTINEL_LLC"]).resolve(strict=True)
        self.assertIn(b"LLVM version 19", subprocess.check_output([llc, "--version"]))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src, ir, llvm, obj = (root / n for n in ("s.dur", "s.durir", "s.ll", "s.o"))
            src.write_bytes(SOURCE)
            ir.write_bytes(subprocess.check_output([dur, "typed", "ir", src]))
            self.assertEqual(ir.read_bytes(), IR)
            llvm.write_bytes(subprocess.check_output([dur, "typed", "llvm", src, "--target", "arm64-macos"]))
            subprocess.run([llc, "-filetype=obj", "-O2", llvm, "-o", obj], check=True)
            self.assertEqual(obj.read_bytes(), OBJ)
            for name in LAYOUT:
                r = s.check_files(ir, obj, name, source_path=src, dur=dur)
                self.assertEqual((r["status"], r["source_ir_match"]), ("VERIFIED_LEAF", True), r)
            src.write_bytes(SOURCE.replace(b"return 42;", b"return 43;"))
            r = s.check_files(ir, obj, "constant", source_path=src, dur=dur)
            self.assertEqual((r["status"], r["source_ir_match"]), ("SOURCE_IR_MISMATCH", False))


if __name__ == "__main__":
    unittest.main()
