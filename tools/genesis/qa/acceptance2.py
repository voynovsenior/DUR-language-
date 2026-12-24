#!/usr/bin/env python3
"""Independent CLI tests for IR2 call/immutable-local extension (no imported compiler code)."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis", type=Path)
    parser.add_argument("--reference", type=Path, required=True, help="first Genesis commit's executable")
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--rustc", default="rustc")
    args = parser.parse_args()
    cli, old = map(lambda p: str(p.resolve(strict=True)), (args.genesis, args.reference))
    n = collections.Counter()
    legacy = [
        "int main(){return -(8 - 3) * 7;}",
        "// кириллица\nint z(int x){return x*6;} int main(){return 1;}",
        "int main(){return 9223372036854775807;}",
    ]
    cases = [
        ("ordered", "int main(){int a=8; int b=3; return z(a,b);} int z(int a,int b){return a-b;}", 5),
        ("forward_backward", "int main(){return z(6,7);} int z(int a,int b){return a_first(a,b)+1;} int a_first(int a,int b){return a*b;}", 43),
        ("reuse", "int f(int a){int b=a+2; int c=b*b; return c-b;} int main(){return f(4)+f(-4);}", 36),
        ("unused", "int main(){int b=9223372036854775807+1; return 2;}", None),
        ("callee_trap", "int main(){return z(9223372036854775807)-1;} int z(int a){return a+1;}", None),
        ("arg_trap", "int main(){return z(9223372036854775807+1, 0);} int z(int a,int b){return b;}", None),
        ("zero_arg", "int main(){return z()+z();} int z(){return 6;}", 12),
    ]
    invalid_sources = [
        "int main(){mut int x=7; return x;}",
        "int main(){int x=7; x=8; return x;}",
        "int main(){return f(1);} int f(int x){return f(x);}",
        "int main(){return f();} int f(){return g();} int g(){return f();}",
        "int main(){return 1;} int f(){return f();}",
        "int main(){return 1;} int f(){return main();}",
        "int main(){return f();} int f(int x){return x;}",
        "int main(){return a;} int f(){return 0;}",
    ]
    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        src = wd/"fixture.dur"
        ir = wd/"fixture.durir"
        def run(argv, reject=False):
            p = subprocess.run(argv, cwd=wd, capture_output=True, timeout=30)
            if (p.returncode != 0) != reject:
                raise RuntimeError(f"{argv}: exit {p.returncode}: {p.stderr!r}")
            return p
        def check(ok, group, desc):
            if not ok:
                raise ValueError(f"{group}: {desc}")
            n[group] += 1
        caps=json.loads(run([cli,"capabilities"]).stdout)
        check(caps["formats"]==["DURIR 1 i64-checked","DURIR 2 i64-checked"]
              and caps["native_m5_verified"] is False and caps["universal_import"] is False,
              "capabilities","explicit supported claims")
        for s in legacy:
            src.write_text(s)
            baseline = run([old,"ir",src]).stdout
            current = run([cli,"ir",src]).stdout
            check(current == baseline and current.startswith(b"DURIR 1 "), "legacy", s)
            check(b'OK DURIR 1' in run([cli,'check',src]).stdout,'capabilities','IR1 check')
            ir.write_bytes(baseline)
            check(run([cli,"ir",ir]).stdout == baseline,"legacy","IR1 decode")
        for name,s,want in cases:
            src.write_text(s)
            raw = run([cli,"ir",src]).stdout
            ir.write_bytes(raw)
            check(b"OK DURIR 2" in run([cli,"check",src]).stdout,"capabilities",name)
            check(raw.startswith(b"DURIR 2 ") and run([cli,"ir",ir]).stdout == raw,"ir2",name)
            for lang in ("c","rust"):
                file = wd/("output.c" if lang=="c" else "output.rs")
                file.write_bytes(run([cli,"convert",src,"--to",lang]).stdout)
                check(run([cli,"convert",ir,"--to",lang]).stdout==file.read_bytes(),"ir2",f"{name} {lang}")
                for opt in (0,2):
                    exe = wd/"execute"
                    tool = [args.cc,"-std=c11",f"-O{opt}"] if lang=="c" else [args.rustc,"-C",f"opt-level={opt}"]
                    run([*tool,file,"-o",exe])
                    p = run([exe],reject=want is None)
                    check((not p.stdout and b"overflow" in p.stderr) if want is None else p.stdout==f"{want}\n".encode(),
                          "native",f"{name} {lang} O{opt}")
            for target in ("arm64-macos","arm64-linux","x86_64-linux"):
                a = run([cli,"llvm",src,"--target",target]).stdout
                b = run([cli,"llvm",ir,"--target",target]).stdout
                check(a==b and b"@dur3_main" in a,"llvm_text",f"{name} {target}")
        for s in invalid_sources:
            src.write_text(s)
            p=run([cli,"ir",src],reject=True)
            check(not p.stdout,"refusal",s)
        base = "DURIR 2 i64-checked\nfn f 0 1 a\narg 0\nend\nfn main 2 3\n"
        valid = base+"const 4\ncall 0\nbind 0\nlocal 0\nend\n"
        invalid = [
            valid.replace("DURIR 2","DURIR 1"),
            valid.replace("bind 0","bind 1"),
            valid.replace("local 0","local 1"),
            valid.replace("call 0","call 1"),
            valid.replace("call 0","call 2"),
            valid.replace("call 0","call +0"),
            valid.replace("const 4\n",""),
            valid.replace("bind 0","const 9\nbind 0"),
            valid.replace("const 4\ncall 0\nbind 0","local 0\nbind 0"),
            "DURIR 2 i64-checked\nfn main 0 1\nconst 42\nend\n",
            # Unused cycle in the module is still invalid.
            "DURIR 2 i64-checked\nfn f 0 1\ncall 1\nend\nfn g 1 2\ncall 0\nend\nfn main 2 3\nconst 9\nend\n",
        ]
        for count, budget in ((33,False),(18,True)):
            # Every function is sorted and well typed; only graph cost/depth differs.
            ns = [f"f{i:02}" for i in range(count)]+["main"]
            rows=["DURIR 2 i64-checked"]
            for i,name in enumerate(ns):
                rows.append(f"fn {name} 0 1")
                if i==0: rows.append("const 1")
                else:
                    rows.append(f"call {i-1}")
                    if budget: rows.extend([f"call {i-1}","add"])
                rows.append("end")
            invalid.append("\n".join(rows)+"\n")
        target=wd/"forbidden.c"
        for s in invalid:
            ir.write_text(s)
            p=run([cli,"convert",ir,"--to","c","--out",target],reject=True)
            check(not p.stdout and not target.exists(),"refusal","invalid IR2")
    print(json.dumps({"result":"passed","checks":dict(n),"total":sum(n.values()),
                      "not_covered":["native LLVM execution","native macOS","whole-program proof"]},sort_keys=True))


if __name__=="__main__":
    main()
