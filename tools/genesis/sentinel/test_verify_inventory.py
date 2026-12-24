"""Bounded inventory coverage, exact replay and status gates."""
import base64
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess
import json
import sys

import sentinel
import verify_source
import verify_inventory

FIX=Path(__file__).parent/"fixtures"


class Inventory(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.compiler=self.root/"compiler"
        self.compiler.write_bytes(b"fixture-only mocked compiler")
        self.compiler.chmod(0o700)

    def inputs(self,fixture):
        source=FIX/(fixture+".dur")
        ir=FIX/(fixture+".durir")
        obj=self.root/"fixture.o"
        obj.write_bytes(base64.b64decode((FIX/(fixture+".macho.b64")).read_bytes()))
        return source,ir,obj

    def compiler_or_skip(self):
        path=os.environ.get("GENESIS_SENTINEL_DUR")
        if not path:
            self.skipTest("set GENESIS_SENTINEL_DUR for genuine compiler replay")
        return Path(path).resolve(strict=True)

    def test_exact_once_full_and_mixed_actual_leaf_checks(self):
        for fixture,total,verified,profile in [
            ("all-leaves",6,6,sentinel.PROFILE),
            ("profile",3,2,sentinel.PROFILE),
            ("select",5,4,sentinel.PROFILE),
            ("divrem",3,2,sentinel.PROFILE),
            ("bitwise",5,4,sentinel.PROFILE_IR6),
            ("bitwise-compose",8,7,sentinel.PROFILE_IR6_COMPOSE),
            ("shifts",3,2,sentinel.PROFILE_IR7),
        ]:
            with self.subTest(fixture=fixture):
                source,ir,obj=self.inputs(fixture)
                # Mock only compiler execution to make this a deterministic
                # test even where no native compiler exists. Leaf checks are real.
                with patch.object(verify_source,"lower_snapshot",return_value=ir.read_bytes()) as replay:
                    r=verify_inventory.verify_inventory(self.compiler,source,ir,obj)
                replay.assert_called_once_with(self.compiler.read_bytes(),source.read_bytes())
                want="ALL_LEAVES_VERIFIED" if total==verified else "PARTIALLY_VERIFIED"
                self.assertEqual((r["status"],r["counts"]),
                                 (want,{"total":total,"verified":verified,"unverified":total-verified}),r)
                self.assertTrue(r["source_ir_match"])
                self.assertEqual(len(r["functions"]),total)
                self.assertEqual(sorted(f["symbol"] for f in r["functions"]),
                                 [f["symbol"] for f in r["functions"]])
                for f in r["functions"]:
                    self.assertIn("profile",f)
                    self.assertEqual(f["object_sha256"],r["object_sha256"])
                    if f["status"]=="VERIFIED_LEAF":
                        self.assertEqual(f["profile"],profile)
                self.assertNotIn("machine_profile",r)  # no fictitious common proof profile

    def test_real_compiler_pinned_fixtures_mutation_and_mismatch(self):
        compiler=self.compiler_or_skip()
        source,ir,obj=self.inputs("all-leaves")
        with patch.object(verify_source,"lower_snapshot",wraps=verify_source.lower_snapshot) as replay:
            full=verify_inventory.verify_inventory(compiler,source,ir,obj)
        self.assertEqual(replay.call_count,1)
        self.assertEqual((full["status"],full["counts"]["verified"]),("ALL_LEAVES_VERIFIED",6),full)
        for fixture,total,verified in [("profile",3,2),("select",5,4),("divrem",3,2),
                                       ("bitwise",5,4),("bitwise-compose",8,7),("shifts",3,2)]:
            source,ir,obj=self.inputs(fixture)
            mixed=verify_inventory.verify_inventory(compiler,source,ir,obj)
            self.assertEqual((mixed["status"],mixed["counts"]),
                             ("PARTIALLY_VERIFIED",{"total":total,"verified":verified,"unverified":total-verified}),mixed)
        source,ir,obj=self.inputs("shifts")
        data=bytearray(obj.read_bytes())
        _,at=sentinel.function_bytes(data,"left_shift")
        data[at]^=1
        obj.write_bytes(data)
        partial=verify_inventory.verify_inventory(compiler,source,ir,obj)
        self.assertEqual((partial["status"],partial["counts"]["verified"]),("PARTIALLY_VERIFIED",1),partial)
        _,at=sentinel.function_bytes(data,"right_shift")
        data[at]^=1
        obj.write_bytes(data)
        none=verify_inventory.verify_inventory(compiler,source,ir,obj)
        self.assertEqual((none["status"],none["counts"]),("UNVERIFIED",{"total":3,"verified":0,"unverified":3}),none)
        changed=self.root/"changed.dur"
        changed.write_bytes(source.read_bytes().replace(b"value << count",b"value >> count",1))
        mismatch=verify_inventory.verify_inventory(compiler,changed,ir,obj)
        self.assertEqual((mismatch["status"],mismatch["counts"]["verified"],mismatch["functions"]),
                         ("SOURCE_IR_MISMATCH",0,[]),mismatch)

    def test_unsupported_canonical_ir2_and_ir4_still_list_all_declarations(self):
        compiler=self.compiler_or_skip()
        for version,text in [
            (2,"int f(int x){int a=x+1;return a;} int main(){return f(0);}\n"),
            (4,"int f(int x){if(x<1){if(x<0){return 1;}else{return 2;}}else{return 3;}} int main(){return f(0);}\n"),
        ]:
            with self.subTest(version=version):
                src=self.root/"new.dur"; ir=self.root/"new.durir"; obj=self.root/"fixture.o"
                src.write_text(text,encoding="utf-8")
                raw=subprocess.check_output([compiler,"ir",src])
                self.assertTrue(raw.startswith(f"DURIR {version} i64-checked\n".encode()))
                ir.write_bytes(raw)
                obj.write_bytes(base64.b64decode((FIX/"all-leaves.macho.b64").read_bytes()))
                r=verify_inventory.verify_inventory(compiler,src,ir,obj)
                self.assertEqual((r["status"],r["source_ir_match"],r["counts"]),
                                 ("UNVERIFIED",True,{"total":2,"verified":0,"unverified":2}),r)

    def test_malformed_inventory_cannot_emit_partial_trusted_result(self):
        source,ir,obj=self.inputs("all-leaves")
        good=ir.read_bytes()
        mutants=[
            good.replace(b"DURIR 1",b"DURIR 8",1),
            good.replace(b"DURIR 1",b"DURIR 2",1),
            good[:-1],
            good.replace(b"fn identity",b"fn add",1),
            good.replace(b"fn identity",b"fn 9invalid",1),
            good.replace(b"fn identity",b"fn "+b"a"*129,1),
            good.replace(b"fn identity",b"fn _aaa",1),
            good.replace(b"fn identity 61 62 a",b"fn identity 61 62 a a",1),
            good.replace(b"fn identity 61 62 a",b"fn identity 61 62"+b" x"*17,1),
            good.replace(b"fn identity 61 62 a",b"fn identity 061 62 a",1),
            good.replace(b"fn identity 61 62 a",b"fn identity 61 65536 a",1),
            good.replace(b"arg 0\nend",b"arg 1\nend",1),
            good.replace(b"arg 0\nend",b"arg 0\n"+b"neg\n"*4096+b"end",1),
            good.replace(b"arg 0\nend",b"arg 0\nunknown\nend",1),
            good.replace(b"arg 0\nend",b"fn malformed\nend",1),
            good.replace(b"arg 0\nend",b"end",1),
            good.replace(b"const 42",b"const 9223372036854775808",1),
            good.replace(b"fn main",b"fn missing",1),
        ]
        for n,bad in enumerate(mutants):
            with self.subTest(case=n):
                self.assertNotEqual(bad,good)
                changed=self.root/"malformed.durir"
                changed.write_bytes(bad)
                # Deliberately model an anomalous trusted replay returning
                # malformed matching bytes; name parser must still refuse.
                with patch.object(verify_source,"lower_snapshot",return_value=bad), \
                     patch.object(sentinel,"check",wraps=sentinel.check) as leaf:
                    r=verify_inventory.verify_inventory(self.compiler,source,changed,obj)
                leaf.assert_not_called()
                self.assertEqual((r["status"],r["functions"],r["counts"]["verified"]),("UNVERIFIED",[],0),r)

    def test_cli_exit_codes_real_fixtures(self):
        compiler=self.compiler_or_skip()
        cli=Path(verify_inventory.__file__).resolve()
        for fixture,code,status in [("all-leaves",0,"ALL_LEAVES_VERIFIED"),
                                    ("shifts",2,"PARTIALLY_VERIFIED")]:
            source,ir,obj=self.inputs(fixture)
            p=subprocess.run([sys.executable,cli,"--dur",compiler,source,ir,obj],capture_output=True,timeout=30)
            self.assertEqual((p.returncode,json.loads(p.stdout)["status"]),(code,status))
        changed=self.root/"changed.dur"
        changed.write_bytes(source.read_bytes().replace(b"value << count",b"value >> count",1))
        p=subprocess.run([sys.executable,cli,"--dur",compiler,changed,ir,obj],capture_output=True,timeout=30)
        self.assertEqual((p.returncode,json.loads(p.stdout)["status"]),(3,"SOURCE_IR_MISMATCH"))


if __name__=="__main__":
    unittest.main()
