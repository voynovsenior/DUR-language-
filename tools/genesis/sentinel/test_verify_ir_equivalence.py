"""L4 ordered neutral rewrites and fail-closed bounded scope controls."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_ir_equivalence as l4
import verify_source


def leaf(rows,version=1,arity=1,name="f"):
    params="".join(f" a{i}" for i in range(arity))
    # rows supplied as comma-delimited canonical instructions, not spaces.
    body=rows.replace(",", "\n")
    return (f"DURIR {version} i64-checked\nfn {name} 0 1{params}\n{body}\nend\n"
            "fn main 2 3\nconst 0\nend\n").encode()


class L4(unittest.TestCase):
    def assert_verified(self,before,after):
        r=l4.compare(before,after,"f")
        self.assertEqual(r["status"],"VERIFIED_EQUIVALENT",r)
        self.assertEqual(r["proof_kind"],"ordered-neutral-identities")
        self.assertIn("normal_form_sha256",r)
        return r

    def assert_unknown(self,before,after):
        r=l4.compare(before,after,"f")
        self.assertEqual(r["status"],"UNKNOWN",r)
        self.assertNotIn("proof_kind",r)
        self.assertNotIn("normal_form_sha256",r)
        return r

    def test_all_supported_identity_rules_and_cross_versions(self):
        for op,constant,version,symmetric in [
            ("add",0,1,True),("sub",0,1,False),("mul",1,1,True),
            ("div",1,5,False),("bitand",-1,6,True),("bitor",0,6,True),
            ("bitxor",0,6,True),("shl",0,7,False),("shr",0,7,False),
        ]:
            with self.subTest(op=op):
                r=self.assert_verified(leaf(f"arg 0,const {constant},{op}",version),leaf("arg 0"))
                self.assertEqual(r["normal_form_operations"],1)
                self.assertEqual(sum(r["before_rewrites"].values()),1)
                if symmetric:
                    self.assert_verified(leaf(f"const {constant},arg 0,{op}",version),leaf("arg 0"))

    def test_identity_chains_preserve_even_potentially_trapping_operand(self):
        # The remaining x/c may divide by zero or trap on MIN/-1.
        original=leaf("const 0,arg 0,arg 1,div,add,const 1,mul,const 0,shl",7,2)
        reference=leaf("arg 0,arg 1,div",5,2)
        r=self.assert_verified(original,reference)
        self.assertEqual(r["before_rewrites"],{"add-left-zero":1,"mul-right-one":1,"shl-right-zero":1})
        self.assertEqual(r["normal_form_operations"],3)
        # 0+x keeps x even if x has an invalid shift, an overflow, a rem fault,
        # or nested arithmetic first-fault order.
        for expr,version in [
            ("arg 0,arg 1,shl",7),("arg 0,arg 1,add",1),
            ("arg 0,arg 1,rem",5),("arg 0,arg 1,div,arg 0,arg 1,shl,add",7),
        ]:
            self.assert_verified(leaf("const 0,"+expr+",add",version,2),leaf(expr,version,2))
        # Equal literal subexpression may be recognized only by the proven
        # neutral rewrite itself, not arbitrary constant folding.
        self.assert_verified(leaf("arg 0,const 0,const 0,add,add"),leaf("arg 0"))

    def test_no_dropping_traps_no_commutation_no_reassociation(self):
        for before,after in [
            (leaf("arg 0,const 0,mul"),leaf("const 0")),
            (leaf("const 1,arg 0,div,const 0,mul",5),leaf("const 0")),
            (leaf("const 0,arg 0,div",5),leaf("const 0")),
            (leaf("arg 0,arg 0,sub"),leaf("const 0")),
            (leaf("arg 0,arg 1,add",1,2),leaf("arg 1,arg 0,add",1,2)),
        ]:
            self.assert_unknown(before,after)
        self.assert_unknown(leaf("arg 0,arg 1,add,arg 2,add",1,3),
                            leaf("arg 0,arg 1,arg 2,add,add",1,3))
        # Left may trap with division_by_zero, right with overflow. A swap
        # changes first arithmetic trap, so normal forms MUST remain distinct.
        left="const 1,arg 0,div"
        right="const 9223372036854775807,arg 1,add"
        self.assert_unknown(leaf(left+","+right+",add",5,2),leaf(right+","+left+",add",5,2))
        self.assert_unknown(leaf("arg 0,const -1,div",5),leaf("arg 0"))
        self.assert_unknown(leaf("arg 0,const 64,shr",7),leaf("arg 0"))
        self.assert_unknown(leaf("arg 0"),leaf("arg 0",1,2))

    def test_scope_and_malformed_inputs(self):
        good=leaf("arg 0")
        for bad in [
            good[:-1],good.replace(b"DURIR 1",b"DURIR 8"),good.replace(b"DURIR 1",b"DURIR 2"),
            good.replace(b"arg 0",b"arg 1"),good.replace(b"arg 0",b"arg 00"),
            good.replace(b"arg 0",b"const 9223372036854775808"),
            good.replace(b"arg 0",b"const -0"),good.replace(b"arg 0",b"add"),
            good.replace(b"arg 0",b"arg 0\narg 0"),good.replace(b"arg 0",b""),
            good.replace(b"arg 0",b"arg 0\nbind 0\nlocal 0"),
            good.replace(b"arg 0",b"call 1"),good.replace(b"arg 0",b"arg 0\nconst 0\neq\nbrfalse 4\nret"),
            good.replace(b"fn f 0 1 a0",b"fn f 00 1 a0"),
            good.replace(b"fn f 0 1 a0",b"fn f 0 65537 a0"),
            good.replace(b"fn f 0 1 a0",b"fn f 0 1 a0 a0"),
            good.replace(b"fn main",b"fn extra"),good+b"fn z 4 5\nconst 0\nend\n",
            good.replace(b"const 0\nend",b"const 1\nend"),
            good.replace(b"arg 0",b"arg 0\n"+b"neg\n"*4096),
        ]:
            with self.subTest(bad=bad[:100]):
                self.assert_unknown(bad,good)
        main=b"DURIR 1 i64-checked\nfn main 0 1\nconst 42\nconst 0\nadd\nend\n"
        simple=b"DURIR 1 i64-checked\nfn main 0 1\nconst 42\nend\n"
        self.assertEqual(l4.compare(main,simple,"main")["status"],"VERIFIED_EQUIVALENT")
        self.assertEqual(l4.compare(good,good,"main")["status"],"UNKNOWN")

    def test_deep_expression_at_bound_uses_iterative_normal_forms(self):
        deep=leaf("arg 0,"+",".join(["neg"]*4095))
        r=self.assert_verified(deep,deep)
        self.assertEqual(r["normal_form_operations"],4096)

    def test_real_compiler_wire_replay_and_cli(self):
        compiler=os.environ.get("GENESIS_SENTINEL_DUR")
        if not compiler:
            self.skipTest("set GENESIS_SENTINEL_DUR for genuine compiler replay")
        compiler=Path(compiler).resolve(strict=True)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td)
            src_a,src_b,ir_a,ir_b=(wd/n for n in ("before.dur","after.dur","before.durir","after.durir"))
            for before,after in [
                ("int f(int x){return 0+(x/1)*1;} int main(){return 0;}\n",
                 "int f(int y){return y;} int main(){return 0;}\n"),
                ("int f(int x){return (1/x)+0;} int main(){return 0;}\n",
                 "int f(int x){return 1/x;} int main(){return 0;}\n"),
                ("int f(int x){return x<<0;} int main(){return 0;}\n",
                 "int f(int x){return x;} int main(){return 0;}\n"),
            ]:
                src_a.write_text(before,encoding="ascii")
                src_b.write_text(after,encoding="ascii")
                ir_a.write_bytes(subprocess.check_output([compiler,"ir",src_a]))
                ir_b.write_bytes(subprocess.check_output([compiler,"ir",src_b]))
                with patch.object(verify_source,"lower_snapshot",wraps=verify_source.lower_snapshot) as replay:
                    r=l4.compare_files(ir_a,ir_b,"f",compiler,src_a,src_b)
                self.assertEqual(replay.call_count,2)
                self.assertEqual((r["status"],r["source_replay_match"]),("VERIFIED_EQUIVALENT",True),r)
                cli=Path(l4.__file__).resolve()
                p=subprocess.run([sys.executable,cli,ir_a,ir_b,"f","--dur",compiler,
                                  "--before-source",src_a,"--after-source",src_b],capture_output=True,timeout=30)
                self.assertEqual(p.returncode,0,p.stderr)
            # Mismatched source prevents a positive even though the two
            # supplied IR expressions alone would be equivalent.
            src_a.write_text("int f(int x){return x+1;} int main(){return 0;}\n",encoding="ascii")
            wrong=l4.compare_files(ir_a,ir_b,"f",compiler,src_a,src_b)
            self.assertEqual((wrong["status"],wrong["source_replay_match"]),("UNKNOWN",False),wrong)
            self.assertNotIn("proof_kind",wrong)
            self.assertEqual(l4.compare_files(ir_a,ir_b,"f",compiler)["status"],"UNKNOWN")
            ir_b.write_bytes(leaf("const 5"))
            p=subprocess.run([sys.executable,Path(l4.__file__).resolve(),ir_a,ir_b,"f"],capture_output=True)
            self.assertEqual(p.returncode,2)


if __name__=="__main__":
    unittest.main()
