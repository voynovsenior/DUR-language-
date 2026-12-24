#!/usr/bin/env python3
"""Independent source-import tests; hostile fixture text is parsed, never run.

Only the explicitly trusted arithmetic fixtures below are compiled/executed
in the native comparison step. No user-provided foreign source is run.
"""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis",type=Path)
    parser.add_argument("--cc",default="cc")
    parser.add_argument("--rustc",default="rustc")
    args=parser.parse_args()
    cli=str(args.genesis.resolve(strict=True))
    counts=collections.Counter()
    rust="""pub fn double(x: i64) -> i64 { x.checked_mul(2i64).unwrap() }
pub fn main() -> i64 {
    let v: i64 = double(20i64);
    if v < 50i64 { v.checked_add(2i64).unwrap() } else { 0i64 }
}
"""
    # C grammar is intentionally bounded to the checked import profile.
    c="""int64_t double_value(int64_t x) { return x * 2; }
int64_t main(void) {
    const int64_t v = double_value(20);
    if (v < 50) { return v + 2; } else { return 0; }
}
"""
    invalid={
        "rust":[
            'fn main()->i64 { 1i64 + 2i64 }',
            'fn main()->i64 { 1i64 * 2i64 }',
            'fn main()->i64 { 1i64 - 2i64 }',
            'fn main()->i64 { unsafe { 1i64 } }',
            'fn main()->i64 { loop { } }',
            'fn main()->i64 { let mut x:i64=1i64; x }',
            'fn main()->i64 { panic!("no"); }',
            'fn main()->i64 { include!("missing.rs") }',
            'fn main()->i64 { std::process::exit(1); }',
            'fn main()->i64 { 1i64.checked_add(2i64).unwrap_or(3i64) }',
            'fn main()->i64 { 9223372036854775808i64 }',
            'fn main()->i64 { f(1i64) } fn f(a:i64)->i64 { f(a) }',
            'fn main()->i64 { let x:*const i64 = 0i64; 1i64 }',
        ],
        "c":[
            '#include "missing.h"\nint64_t main(void){return 1;}',
            '#define X 3\nint64_t main(void){return X;}',
            'int64_t main(void){while(1){ } return 0;}',
            'int64_t main(void){return *(int64_t*)0;}',
            'int64_t main(void){int64_t *p=0;return 0;}',
            'int64_t main(void){return system("false");}',
            'int64_t main(void){return 9223372036854775808;}',
            'int64_t main(void){return 2147483647 + 1;}',
            'int64_t f(int64_t x){return f(x);} int64_t main(void){return f(1);}',
            'int64_t main(void){return 0;} int64_t x;',
        ],
    }
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        def run(argv,reject=False):
            p=subprocess.run(argv,cwd=wd,capture_output=True,timeout=30)
            if (p.returncode!=0)!=reject:
                raise RuntimeError(f"{argv}: exit {p.returncode}: {p.stderr!r}")
            return p
        def check(ok,category,detail):
            if not ok: raise ValueError(f"{category}: {detail}")
            counts[category]+=1
        caps=json.loads(run([cli,"capabilities"]).stdout)
        check(caps["bounded_source_import"]==["c","rust"] and caps["universal_import"] is False,
              "capabilities","explicit restricted import claim")
        for lang,text,suffix in (("c",c,"c"),("rust",rust,"rs")):
            foreign=wd/f"input.{suffix}"; foreign.write_text(text)
            target=wd/f"recovered-{lang}.dur"
            command=[cli,"import-source",foreign,"--from",lang]
            output=run(command).stdout
            check(output==run(command).stdout and bool(output),"import",lang+" deterministic")
            run([*command,"--out",target])
            check(target.read_bytes()==output,"import",lang+" file output")
            res=json.loads(run([cli,"run",target]).stdout)
            check(res["outcome"]=="returned" and res["value"]=="42","vm",lang+" original")
            # Actual original C/Rust fixture, with a tiny wrapper around the fragment's
            # main. C main in this restricted source profile is not the hosted ABI.
            harness=wd/f"harness.{suffix}"
            if lang=="c":
                harness.write_text('#include <stdint.h>\n#include <inttypes.h>\n#include <stdio.h>\n#define main fixture_main\n#include "input.c"\n#undef main\nint main(void){printf("%" PRId64 "\\n", fixture_main());}\n')
            else:
                harness.write_text('#[path="input.rs"] mod fixture;\nfn main(){println!("{}",fixture::main());}\n')
            exe=wd/"original-native"
            tool=[args.cc,"-std=c11","-O2"] if lang=="c" else [args.rustc,"-O"]
            run([*tool,harness,"-o",exe])
            check(run([exe]).stdout==b"42\n","native",lang+" original")
            # Trusted arithmetic fixture only: edit changing ordinary source semantics.
            foreign.write_text(text.replace("20i64","21i64") if lang=="rust" else text.replace("(20)","(21)"))
            changed=run(command).stdout
            target.write_bytes(changed)
            res=json.loads(run([cli,"run",target]).stdout)
            check(changed!=output and res["value"]=="44","vm",lang+" changed foreign literal")
            run([*tool,harness,"-o",exe])
            check(run([exe]).stdout==b"44\n","native",lang+" edited")
            foreign.write_text(text)
            check(not run([*command,"--out",target],reject=True).stdout and target.read_bytes()==changed,
                  "refusal",lang+" no clobber")
            # Compile the trustworthy translated DUR and compare the native result at O0/O2.
            target.write_bytes(output)
            file=wd/f"generated.{suffix}"
            file.write_bytes(run([cli,"convert",target,"--to",lang]).stdout)
            for optimization in (0,2):
                exe=wd/"probe"
                tool=[args.cc,"-std=c11",f"-O{optimization}"] if lang=="c" else [args.rustc,"-C",f"opt-level={optimization}"]
                run([*tool,file,"-o",exe])
                check(run([exe]).stdout==b"42\n","native",lang+str(optimization))
            # Metadata import is a separate, unchanged route.
            sidecar=wd/"old.durir"; sidecar.write_bytes(run([cli,"ir",target]).stdout)
            meta=[cli,"import",file,"--from",lang,"--ir",sidecar]
            check(run(meta).stdout==run([cli,"recover",sidecar]).stdout,"metadata",lang+" import")
            file.write_bytes(file.read_bytes()+b"\n")
            check(not run(meta,reject=True).stdout,"metadata",lang+" unchanged requirement")
            # C signed overflow has undefined source behavior; do not run it natively.
            # The translated DUR is deliberately checked. Rust specifies panic on unwrap.
            overflow=("int64_t main(void){return 9223372036854775807 + 1;}" if lang=="c"
                      else "fn main()->i64 { 9223372036854775807i64.checked_add(1i64).unwrap() }")
            foreign.write_text(overflow)
            target.write_bytes(run(command).stdout)
            result=json.loads(run([cli,"run",target]).stdout)
            check(result["outcome"]=="trapped" and result["trap"]["kind"]=="overflow","vm",lang+" checked overflow")
            no=wd/"never-created.dur"
            for bad in invalid[lang]:
                foreign.write_text(bad)
                check(not run([*command,"--out",no],reject=True).stdout and not no.exists(),
                      "refusal",lang+" unsupported construct")
            foreign.write_text(invalid[lang][0])
            old=target.read_bytes()
            check(not run([*command,"--out",target],reject=True).stdout and target.read_bytes()==old,
                  "refusal",lang+" invalid source cannot overwrite")
            deeply_nested=("int64_t main(void){return "+"("*200+"1"+")"*200+";}" if lang=="c"
                           else "fn main()->i64 { "+"("*200+"1i64"+")"*200+" }")
            foreign.write_text(deeply_nested)
            check(not run([*command,"--out",no],reject=True).stdout and not no.exists(),
                  "refusal",lang+" syntax depth limit")
            for bad in (b"\xff",b" "*65537):
                foreign.write_bytes(bad)
                check(not run([*command,"--out",no],reject=True).stdout and not no.exists(),
                      "refusal",lang+" bad encoding/size")
            wrong=wd/"wrong.txt"; wrong.write_text(text)
            check(not run([cli,"import-source",wrong,"--from",lang],reject=True).stdout,
                  "refusal",lang+" wrong suffix")
    print(json.dumps({"result":"passed","checks":dict(counts),"total":sum(counts.values()),
                      "not_covered":["general foreign imports","arbitrary foreign execution","native macOS","whole-program proof"]},sort_keys=True))


if __name__=="__main__":
    main()
