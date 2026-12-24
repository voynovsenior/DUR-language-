"""Exact bounded Boolean terminal tree proof controls."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import verify_typed_boolean_equivalence as v

def wire(rows,n=2):
    signature="".join(f" p{i}:bool" for i in range(n))
    parts=["DURIR 8 i64-bool-checked","fn main 2 3 i64","const 0","ret","end",
           f"fn proof 0 1 bool{signature}",*rows,"end"]
    return ("\n".join(parts)+"\n").encode()

def tree(condition,yes,no):
    """Build relative rows for a two-way tree using absolute IR positions."""
    # Child branch destinations are rebased through recursion.
    return ("branch",condition,yes,no)

def encode(layout,offset=0):
    if layout[0]=="leaf":
        return layout[1]+["ret"]
    _,cond,yes,no=layout
    left=encode(yes,offset+len(cond)+1)
    target=offset+len(cond)+1+len(left)
    right=encode(no,target)
    return cond+[f"brfalse {target}"]+left+right

T=("leaf",["bool true"])
F=("leaf",["bool false"])

class TreeProof(unittest.TestCase):
    def test_branch_vs_postfix_not(self):
        branch=wire(encode(tree(["arg 0"],F,T)),1)
        straight=wire(["arg 0","not","ret"],1)
        r=v.compare(branch,straight,"proof")
        self.assertEqual((r["status"],r["checked_inputs"],r["before_operations"],r["after_operations"]),
                         ("VERIFIED",2,6,3))
        self.assertEqual(r["profile"],v.BRANCH_PROFILE)
        self.assertEqual(r["truth_table_sha256"],r["candidate_truth_table_sha256"])
        self.assertEqual(v.compare(straight,straight,"proof")["profile"],v.PROFILE)

    def test_eight_input_nested_branch_equivalence_and_mutant(self):
        layout=T
        for i in reversed(range(8)):
            layout=tree([f"arg {i}"],layout,F)
        branch=wire(encode(layout),8)
        reverse=T
        for i in range(8):
            reverse=tree([f"arg {i}"],reverse,F)
        r=v.compare(branch,wire(encode(reverse),8),"proof")
        self.assertEqual((r["status"],r["checked_inputs"]),("VERIFIED",256))
        mutant=tree(["arg 0"],layout,T)
        r=v.compare(branch,wire(encode(mutant),8),"proof")
        self.assertEqual(r["status"],"FAILED")
        self.assertEqual(r["counterexample"],{"args":[False]*8,"before":False,"after":True})
        # Direct independent Python oracle, not the checker on both sides.
        n,ops=v.parse(branch,"proof")
        for args in itertools.product((False,True),repeat=n):
            self.assertEqual(v.evaluate(ops,args),all(args))

    def test_nested_target_depth_limit(self):
        layout=T
        for i in range(16):
            layout=tree(["arg 0"],layout,F)
        body=wire(encode(layout),1)
        self.assertEqual(v.compare(body,body,"proof")["status"],"VERIFIED")
        too_deep=wire(encode(tree(["arg 0"],layout,F)),1)
        self.assertEqual(v.compare(too_deep,too_deep,"proof")["status"],"UNSUPPORTED")

    def test_op_limit_with_branch(self):
        body=encode(tree(["arg 0"]+["not"]*250,T,F))
        self.assertEqual(len(body),256)
        self.assertEqual(v.compare(wire(body,1),wire(body,1),"proof")["status"],"VERIFIED")
        bigger=encode(tree(["arg 0"]+["not"]*251,T,F))
        self.assertEqual(v.compare(wire(bigger,1),wire(bigger,1),"proof")["status"],"UNSUPPORTED")

    def test_malformed_including_unreachable_arms_fail_closed(self):
        rows=encode(tree(["bool true"],T,F))
        base=wire(rows)
        nested=encode(tree(["arg 0"],tree(["arg 1"],T,F),T))
        for bad in [
            ["bool true","brfalse 0","bool true","ret","bool false","ret"],
            ["bool true","brfalse 2","bool true","ret","bool false","ret"],
            ["bool true","brfalse 3","bool true","ret","bool false","ret"],
            ["bool true","brfalse 5","bool true","ret","bool false","ret"],
            ["bool true","brfalse 6","bool true","ret","bool false","ret"],
            ["bool true","brfalse 04","bool true","ret","bool false","ret"],
            ["bool true","brfalse +4","bool true","ret","bool false","ret"],
            ["bool true","bool true","brfalse 5","bool true","ret","bool false","ret"],
            ["brfalse 3","bool true","ret","bool false","ret"],
            ["bool true","brfalse 4","bool true","ret","not","ret"],
            ["bool true","brfalse 4","bool true","ret","const 0","ret"],
            ["bool true","brfalse 4","bool true","ret","call 0","ret"],
            ["bool true","brfalse 4","bool true","ret","bind 0","ret"],
            ["bool true","brfalse 4","bool true","ret","local 0","ret"],
            ["bool true","brfalse 4","bool true","ret","arg 2","ret"],
            ["bool true","brfalse 4","bool true","ret","eq","ret"],
            ["bool true","brfalse 4","bool true","ret","bool false","bool false","ret"],
            rows+["bool true","ret"],
            [*nested[:3],"brfalse 9",*nested[4:]], # jump past nested subtree
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(v.compare(base,wire(bad),"proof")["status"],"UNSUPPORTED")

    @unittest.skipUnless(os.environ.get("GENESIS_SENTINEL_DUR"),"actual lazy Bool compiler gate")
    def test_real_compiler_wire_and_vm(self):
        compiler=os.environ["GENESIS_SENTINEL_DUR"]
        # Explicit terminal branches are equivalent to lazily computed Bool
        # return expressions in the new source profile; mutants are not.
        variants={
            "lazy":"return a && (b || !c);",
            "tree":"if(a){if(b){return true;}else{return !c;}}else{return false;}",
            "mutant":"return a || (b && !c);",
        }
        with tempfile.TemporaryDirectory() as td:
            paths={}
            for key,body in variants.items():
                source=Path(td)/(key+".dur")
                source.write_text(f"bool proof(bool a,bool b,bool c){{{body}}} int main(){{return 0;}}")
                target=source.with_suffix(".durir")
                subprocess.run([compiler,"typed","ir",str(source),"--out",str(target)],
                               check=True,capture_output=True,timeout=10)
                paths[key]=target
            report=v.compare_files(paths["lazy"],paths["tree"],"proof")
            self.assertEqual((report["status"],report["checked_inputs"]),("VERIFIED",8))
            self.assertEqual(report["profile"],v.BRANCH_PROFILE)
            self.assertEqual(v.compare_files(paths["lazy"],paths["mutant"],"proof")["status"],"FAILED")
            for args in itertools.product((False,True),repeat=3):
                for key in variants:
                    cmd=[compiler,"typed","run",str(paths[key]),"--function","proof"]
                    for arg in args: cmd+=["--arg",str(arg).lower()]
                    result=json.loads(subprocess.run(cmd,check=True,capture_output=True,timeout=10).stdout)
                    a,b,c=args
                    expected=a or (b and not c) if key=="mutant" else a and (b or not c)
                    self.assertEqual(result["value"],{"bool":expected})

if __name__=="__main__":
    unittest.main()
