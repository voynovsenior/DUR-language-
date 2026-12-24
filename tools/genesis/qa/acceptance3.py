#!/usr/bin/env python3
"""Public-CLI IR3 acceptance: outcomes, lazy branches, wire and scope boundaries."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis", type=Path)
    parser.add_argument("--ir1-reference", type=Path, required=True)
    parser.add_argument("--ir2-reference", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--rustc", default="rustc")
    args = parser.parse_args()
    cli, old1, old2 = [str(x.resolve(strict=True)) for x in
                       (args.genesis, args.ir1_reference, args.ir2_reference)]
    counts = collections.Counter()
    # Hard-coded expected outcomes (not derived from emitted DURIR, C, or LLVM).
    vectors = [
        ("eq", "==", -2,-2,True), ("eq", "==",-2,2,False),
        ("ne", "!=", -2,2,True), ("ne","!=",2,2,False),
        ("lt","<",-2,0,True), ("lt","<",0,-2,False),
        ("le","<=",2,2,True), ("le","<=",2,-2,False),
        ("gt",">",0,-2,True), ("gt",">",-2,0,False),
        ("ge",">=",-9223372036854775808,-9223372036854775808,True),
        ("ge",">=",-9223372036854775808,9223372036854775807,False),
    ]
    cases = [(name+str(i),f"int main(){{if ({a} {op} {b}) {{return -11;}} else {{return 22;}}}}", -11 if yes else 22)
             for i,(name,op,a,b,yes) in enumerate(vectors)]
    cases.extend([
        ("skip_else", "int main(){if(1==1){return 21;}else{return 9223372036854775807+1;}}",21),
        ("skip_true", "int main(){if(1!=1){return 9223372036854775807+1;}else{return 22;}}",22),
        ("take_true_trap", "int main(){if(1==1){return 9223372036854775807+1;}else{return 0;}}",None),
        ("take_false_trap", "int main(){if(1!=1){return 0;}else{return 9223372036854775807+1;}}",None),
        ("lhs_trap", "int main(){if(9223372036854775807+1<0){return 1;}else{return 2;}}",None),
        ("rhs_trap", "int main(){if(0<9223372036854775807+1){return 1;}else{return 2;}}",None),
        ("calls_and_local", "int f(int x){int a=x+1; if(a<0){return -a;}else{return a;}} int main(){return f(-4)+f(5);}",9),
    ])
    demo=Path(__file__).resolve().parents[3]/"examples/genesis/branch_demo.dur"
    cases.append(("example",demo.read_text(),42))
    invalid_sources=[
        "int main(){if(1<2){return 3;}}",
        "int main(){if(1<2){int x=3; return x;}else{return 4;}}",
        "int main(){if(1<2){return 3;}else{int x=4;return x;}}",
        "int main(){if(1<2){if(2<3){return 3;}else{return 4;}}else{return 5;}}",
        "int main(){if(true){return 3;}else{return 4;}}",
        "int main(){if(1<2 && 2<3){return 3;}else{return 4;}}",
        "int main(){if(1<2){return 3;}else{return 4;}return 5;}",
    ]
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        src=wd/"case.dur"; ir=wd/"case.durir"
        def run(argv, reject=False):
            p=subprocess.run(argv,cwd=wd,capture_output=True,timeout=30)
            if (p.returncode != 0)!=reject:
                raise RuntimeError(f"{argv}: exit {p.returncode}: {p.stderr!r}")
            return p
        def check(ok,category,detail):
            if not ok:
                raise ValueError(f"{category}: {detail}")
            counts[category]+=1
        for ref,version,sources in [(old1,1,["int main(){return -3*(7-2);}", "// пример\nint main(){return 42;}"]),
                                    (old2,2,["int helper(int x){return x*2;} int main(){return helper(21);}",
                                             "int main(){int x=5;return x*x;}"])]:
            for s in sources:
                src.write_text(s)
                baseline=run([ref,"ir",src]).stdout
                ir.write_bytes(baseline)
                check(baseline.startswith(f"DURIR {version} ".encode()) and
                      run([cli,"ir",src]).stdout==baseline and run([cli,"ir",ir]).stdout==baseline,
                      "legacy",s)
        caps=json.loads(run([cli,"capabilities"]).stdout)
        check("DURIR 3 i64-checked" in caps["formats"] and not caps["native_m5_verified"],
              "capabilities","IR3 exposed with M5 caveat")
        for name,s,want in cases:
            src.write_text(s); raw=run([cli,"ir",src]).stdout; ir.write_bytes(raw)
            check(raw.startswith(b"DURIR 3 ") and run([cli,"ir",ir]).stdout==raw,"wire",name)
            check(b"OK DURIR 3" in run([cli,"check",src]).stdout,"wire",name+" check")
            for lang,suffix,tool in (("c","c",args.cc),("rust","rs",args.rustc)):
                file=wd/f"generated.{suffix}"
                file.write_bytes(run([cli,"convert",src,"--to",lang]).stdout)
                check(run([cli,"convert",ir,"--to",lang]).stdout==file.read_bytes(),"wire",name+lang)
                for opt in (0,2):
                    exe=wd/"probe"
                    cmd=[tool,"-std=c11",f"-O{opt}"] if lang=="c" else [tool,"-C",f"opt-level={opt}"]
                    run([*cmd,file,"-o",exe])
                    p=run([exe],reject=want is None)
                    check((not p.stdout and b"overflow" in p.stderr) if want is None else p.stdout==f"{want}\n".encode(),
                          "native",f"{name} {lang} O{opt}")
            for target in ("arm64-macos","arm64-linux","x86_64-linux"):
                a=run([cli,"llvm",src,"--target",target]).stdout
                check(a==run([cli,"llvm",ir,"--target",target]).stdout and b"br i1" in a,
                      "llvm_text",f"{name} {target}")
        for s in invalid_sources:
            src.write_text(s)
            check(not run([cli,"ir",src],reject=True).stdout,"refusal",s)
        # 0 const, 1 const, 2 lt, 3 brfalse, 4 const, 5 ret, 6 const, 7 ret.
        valid="DURIR 3 i64-checked\nfn main 0 1\nconst 1\nconst 2\nlt\nbrfalse 6\nconst 3\nret\nconst 4\nret\nend\n"
        ir.write_text(valid)
        check(run([cli,"ir",ir]).stdout==valid.encode(),"wire","manual canonical CFG")
        invalid=[
            valid.replace("DURIR 3","DURIR 2"), valid.replace("brfalse 6","brfalse 5"),
            valid.replace("brfalse 6","brfalse 7"), valid.replace("brfalse 6","brfalse 8"),
            valid.replace("brfalse 6","brfalse 0"), valid.replace("brfalse 6","brfalse +6"),
            valid.replace("lt\n","add\n"), valid.replace("lt\n",""),
            valid.replace("const 1\n","const 9\nconst 1\n"),
            valid.replace("const 3\nret","const 3\nconst 8\nret"),
            valid.replace("const 4\nret","ret"),
            valid.replace("const 4\nret","const 4\nconst 5\nlt\nret"),
            valid.replace("const 3\nret","const 3\nbind 0\nlocal 0\nret").replace("brfalse 6","brfalse 8"),
            valid.replace("const 4\nret","const 4\nret\nconst 5\nret"),
            valid.replace("const 3\nret","const 3"),
            "DURIR 3 i64-checked\nfn main 0 1\nconst 2\nend\n",
            valid.replace("const 4\nret","const 4\nconst 0\nlt\nbrfalse 11\nconst 6\nret\nconst 5\nret"),
        ]
        for s in invalid:
            ir.write_text(s); path=wd/"no.c"
            p=run([cli,"convert",ir,"--to","c","--out",path],reject=True)
            check(not p.stdout and not path.exists(),"refusal","malformed CFG")
    print(json.dumps({"result":"passed","checks":dict(counts),"total":sum(counts.values()),
                      "not_covered":["native LLVM execution","native macOS","whole-program proof"]},sort_keys=True))


if __name__=="__main__":
    main()
