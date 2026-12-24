#!/usr/bin/env python3
"""Independent bounded metadata-free C/Rust -> DUR IR6 differential acceptance.

Native execution is limited to the trusted arithmetic fixtures below. Invalid
foreign source is only parsed by Genesis, never compiled/executed.
"""
import argparse
import collections
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MIN=-(1<<63)
MAX=(1<<63)-1
VALS=[MIN,MIN+1,-0x5555555555555555,-2,-1,0,1,2,0x5555555555555555,MAX]

C_FUNCS={
    "both":"return a & b;", "either":"return a | b;", "different":"return a ^ b;",
    "invert":"return ~a;", "precedence":"return a | b ^ a & b;",
    "addprec":"return a | b & 7 + 1;", "negative":"return (~a) & ~b;",
    "cmp":"if ((a & 1) == 0){return ~b;}else{return a ^ b;}",
}
R_FUNCS={
    "both":"a & b", "either":"a | b", "different":"a ^ b", "invert":"!a",
    "precedence":"a | b ^ a & b", "negative":"!a & !b",
    "cmp":"if a & 1i64 == 0i64 { !b } else { a ^ b }",
    "methodprec":"!a.checked_rem(7i64).unwrap() ^ b",
    "methodparen":"(!a).checked_rem(7i64).unwrap() ^ b",
}
C_CONST_CASES=[
    ("~0",-1),("~2147483647",-2147483648),("~2147483648",-2147483649),
    ("~(-2147483647-1)",2147483647),("~2147483647 + 2147483647",-1),
    ("~2147483647 | 4294967296",-2147483648),
    ("(~0) & 4294967296",4294967296),("~(~2147483647)",2147483647),
    ("1 | 2 ^ 3 & 4",3),("1 ^ 3 & 1",0),("1 & 2 + 1",1),
    ("(1 | 2) ^ (3 & 4)",3),("~0 ^ -1",0),
]
R_CONST_CASES=[
    ("!0i64",-1),("!9223372036854775807i64",MIN),("!(-9223372036854775808i64)",MAX),
    ("!(-1i64)",0),("1i64 | 2i64 ^ 3i64 & 4i64",3),("1i64 ^ 3i64 & 1i64",0),
    ("!1i64.checked_add(1i64).unwrap()",-3),
    ("(!1i64).checked_add(1i64).unwrap()",-1),
    ("!!0i64",0),
]
C_BAD=[
    "return 1 && 2;","return 1 || 2;","return !1;","return 1 << 2;","return 1 >> 2;",
    "return 1 & 1U;","return 1 & 0x1;","return 1 & 01;","return (int64_t)1;",
    "int64_t a=1;return &a;","int64_t a=1;a &= 2;return a;",
    "return ~2147483647-1;","return ~(-2147483647-1)+1;",
    "return (~2147483647)/(-1);","return (~2147483647)%(-1);",
    # C precedence: equality binds tighter than &, so an integer with a
    # boolean-comparison operand is outside this scalar importer profile.
    "if (3 & 1 == 0){return 1;}else{return 0;}",
    "return 1 & (2 == 2);",
]
R_BAD=[
    "1i64 && 2i64","1i64 || 2i64","~1i64","1i64 << 1i64","1i64 >> 1i64",
    "1i64 | 2","1u64 | 2u64","1i32 ^ 2i32","0x1i64 & 1i64",
    "1i64 + 2i64 & 3i64","1i64 & 2i64 - 1i64",
    "1i64 & true","1i64 & (2i64 == 2i64)","!false",
    "let a=1i64; &a","let a=1i64; a &= 2i64; a",
]


def run_tests(binary,reference,cc,rustc,baseline_only):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        def run(*cmd,deny=False):
            p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=60)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{cmd}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def lower(text,lang,target=None,exe=binary,deny=False):
            foreign=root/("case.c" if lang=="c" else "case.rs")
            foreign.write_text(text)
            args=[exe,"import-source",foreign,"--from",lang]
            if target: args.extend(["--out",target])
            return run(*args,deny=deny)
        def vm(src,fn,args=()):
            flags=[binary,"run",src,"--function",fn]
            for a in args: flags.extend(["--arg",str(a)])
            data=json.loads(run(*flags))
            check(data["outcome"]=="returned","vm","defined arithmetic")
            return int(data["value"])
        def make_c(body): return "int64_t main(void){"+body+"}"
        def make_r(body): return "fn main()->i64{"+body+"}"
        src=root/"imported.dur"
        if baseline_only:
            for lang,text in [("c",make_c("return ~0;")),("rust",make_r("!0i64"))]:
                lower(text,lang,deny=True)
                check(True,"baseline","missing import support "+lang)
            return counts
        # Exact pre-existing imported text and old IR bytes for legacy inputs.
        for lang,text in [("c",make_c("return 6*7;")),
                          ("c",make_c("if (2 < 3){return 84/2;}else{return 0;}")),
                          ("rust",make_r("6i64.checked_mul(7i64).unwrap()")),
                          ("rust",make_r("if 1i64==1i64 {84i64.checked_div(2i64).unwrap()}else{0i64}"))]:
            old=lower(text,lang,exe=reference)
            new=lower(text,lang)
            check(old==new,"legacy",lang+" translated bytes")
            src.write_bytes(new)
            check(run(binary,"ir",src)==run(reference,"ir",src),"legacy",lang+" IR bytes")
        for lang,make,bads in [("c",make_c,C_BAD),("rust",make_r,R_BAD)]:
            for body in bads:
                badout=root/"badout.dur"
                lower(make(body),lang,badout,deny=True)
                check(not badout.exists(),"reject",f"{lang}: {body}")
            src.write_bytes(b"keep")
            valid=make("return ~0;" if lang=="c" else "!0i64")
            lower(valid,lang,src,deny=True)
            check(src.read_bytes()==b"keep","reject","no-clobber")
        # Do not execute undefined C arithmetic. Only the imported checked
        # semantics are tested on these exceptional values.
        for lang,text,kind in [
            ("c", "int64_t f(int64_t a){return (~a) - 1;} int64_t main(void){return f(9223372036854775807);}", "overflow"),
            ("rust", "fn main()->i64{(!9223372036854775807i64).checked_sub(1i64).unwrap()}", "overflow"),
            ("rust", "fn main()->i64{!1i64.checked_div(0i64).unwrap()}", "division_by_zero"),
        ]:
            src.write_bytes(lower(text,lang))
            got=json.loads(run(binary,"run",src))
            check(got["outcome"]=="trapped" and got["trap"]["kind"]==kind,"trap",lang+" checked "+kind)
        for lang,funcs,constants in [("c",C_FUNCS,C_CONST_CASES),("rust",R_FUNCS,R_CONST_CASES)]:
            if lang=="c":
                text="".join(f"int64_t {n}(int64_t a,int64_t b){{{body}}}\n" for n,body in funcs.items())
                text+="".join(f"int64_t lit_{i}(void){{return {expr};}}\n" for i,(expr,_) in enumerate(constants))
                # C importer admits only previously declared call targets; main last.
                text+="int64_t main(void){return 42;}"
            else:
                text="".join(f"fn {n}(a:i64,b:i64)->i64{{{body}}}\n" for n,body in funcs.items())
                text+="".join(f"fn lit_{i}()->i64{{{expr}}}\n" for i,(expr,_) in enumerate(constants))
                text+="fn main()->i64{42i64}"
            src.write_bytes(lower(text,lang))
            check(run(binary,"ir",src).startswith(b"DURIR 6 "),"wire",lang)
            check(src.read_bytes()==lower(text,lang),"wire",lang+" deterministic")
            calls=[(fn,args,None) for fn,args in itertools.product(funcs,itertools.product(VALS,VALS))]
            calls += [(f"lit_{i}",(),want) for i,(_,want) in enumerate(constants)]
            # Only self-authored valid fixtures, never a caller's source. Rename
            # the nonstandard fragment main and append the hosted runner.
            rewritten=re.sub(r"\bmain\s*\(","fragment_main(",text)
            if lang=="c":
                def lit(x): return "(-INT64_MAX-INT64_C(1))" if x==MIN else f"INT64_C({x})" if x>=0 else f"(-INT64_C({-x}))"
                native=root/"native.c"
                items="".join(f'printf("%" PRId64 "\\n",{f}({",".join(map(lit,args))}));\n' for f,args,_ in calls)
                native.write_text("#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n"+rewritten+"\nint main(void){"+items+"return 0;}")
                exe=root/"native-c"
                run(cc,"-std=c11","-fsanitize=undefined","-fno-sanitize-recover=all",native,"-o",exe)
            else:
                native=root/"native.rs"
                items="".join(f'println!("{{}}",{f}({",".join(str(a)+"i64" for a in args)}));\n' for f,args,_ in calls)
                native.write_text(rewritten+"\nfn main(){"+items+"}")
                exe=root/"native-rust"
                run(rustc,"--crate-name","ir6_import_fixture",native,"-o",exe)
            observed=run(exe).decode().splitlines()
            check(len(observed)==len(calls),"native",lang+" complete results")
            for (fn,args,want),actual in zip(calls,observed):
                value=vm(src,fn,args)
                check(value==int(actual) and (want is None or value==want),"native",(lang,fn,args,value,actual,want))
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path); p.add_argument("--reference",type=Path)
    p.add_argument("--cc",default="cc"); p.add_argument("--rustc",default="rustc")
    p.add_argument("--baseline-only",action="store_true")
    opt=p.parse_args()
    binary=opt.genesis.resolve(strict=True)
    if not opt.baseline_only and not opt.reference: p.error("--reference is required unless --baseline-only")
    reference=opt.reference.resolve(strict=True) if opt.reference else binary
    counts=run_tests(binary,reference,opt.cc,opt.rustc,opt.baseline_only)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"signed bitwise source import; finite defined native inputs"},sort_keys=True))
