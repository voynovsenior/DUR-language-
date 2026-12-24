#!/usr/bin/env python3
"""Independent signed i64 IR5 division/remainder and compatibility checks."""
import argparse
import collections
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63) - 1
ROOT = Path(__file__).resolve().parents[1]
PROGRAM = """int q(int a,int b){return a/b;}
int r(int a,int b){return a%b;}
int first(int a,int b){return (a+1)/b;}
int later(int a,int b){return (a/b)+(9223372036854775807+1);}
int lazy(int a,int b){if(a==0){return 42;}else{return a/b;}}
int main(){return lazy(0,0);}
"""


def run_all(binary, reference):
    counts = collections.Counter()
    def check(ok, group, detail):
        if not ok:
            raise AssertionError(f"{group}: {detail}")
        counts[group] += 1
    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        src, ir, out = [wd / f for f in ("sample.dur","sample.durir","new.out")]
        def invoke(*args, reject=False, exe=binary):
            p = subprocess.run([exe,*args], cwd=wd, capture_output=True, timeout=30)
            if (p.returncode != 0) != reject or (reject and (not p.stderr or p.stdout)):
                raise AssertionError(f"{args}: exit {p.returncode} stdout={p.stdout[:200]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def js(*args):
            return json.loads(invoke(*args))
        src.write_text(PROGRAM)
        raw = invoke("ir",src)
        ir.write_bytes(raw)
        check(raw.startswith(b"DURIR 5 i64-checked\n") and b"\ndiv\n" in raw and b"\nrem\n" in raw,
              "wire","IR5 div/rem")
        check(invoke("ir",ir)==raw,"wire","canonical bytes")
        cases = list(itertools.product([MIN,MIN+1,-7,-1,0,1,7,MAX],[MIN,-7,-1,0,1,7,MAX]))
        for a,b in cases:
            for fn in ["q","r"]:
                flags = ["--function",fn,"--arg",str(a),"--arg",str(b),"--trace","16"]
                report = js("run",ir,*flags)
                check(report==js("run",src,*flags),"trace","source/IR path equivalence")
                trap = "division_by_zero" if b==0 else "overflow" if a==MIN and b==-1 else None
                if trap:
                    check(report["outcome"]=="trapped" and report["trap"]["kind"]==trap and
                          report["trap"]["pc"]==2 and report["trace"][-1]["phase"]=="before",
                          "arithmetic",(fn,a,b,trap))
                else:
                    # Independent arbitrary-precision quotient, not Python floor division or float.
                    quotient = (abs(a)//abs(b)) * (-1 if (a<0)!=(b<0) else 1)
                    want = quotient if fn=="q" else a-quotient*b
                    check(report["outcome"]=="returned" and report["value"]==str(want),
                          "arithmetic",(fn,a,b,want))
                check(report["fuel_used"]==3,"fuel",(fn,a,b))
                fuel2=js("run",ir,*flags,"--fuel","2")
                check(fuel2["trap"]["kind"]=="fuel_exhausted" and fuel2["trap"]["pc"]==2,
                      "fuel","fuel before arithmetic")
        for fn,a,b,kind,pc in [("first",MAX,0,"overflow",2),("later",1,0,"division_by_zero",2),
                            ("later",MIN,-1,"overflow",2),("later",1,2,"overflow",5)]:
            result=js("run",ir,"--function",fn,"--arg",str(a),"--arg",str(b),"--trace","64")
            check(result["trap"]["kind"]==kind and result["trap"]["pc"]==pc and
                  result["trace"][-1]["phase"]=="before" and result["fuel_used"]==pc+1,
                  "first_error",(fn,kind,pc))
        lazy=js("run",ir,"--trace","100")
        check(lazy["value"]=="42" and not any(e["function"]=="lazy" and e["pc"]>=6 for e in lazy["trace"]),
              "trace","untaken zero division")
        plan=js("shield",ir)
        check(plan["max_fuel"]==13 and lazy["fuel_used"]==9,"shield","includes untaken div")
        invoke("shield",ir,"--budget","13")
        invoke("shield",ir,"--budget","12",reject=True)
        check(True,"shield","exact static bound")
        failed=js("run",ir,"--function","r","--arg","1","--arg","0","--trace","16")
        tracefile=wd/"trace.json"; tracefile.write_text(json.dumps(failed))
        check(b"event 4 |" in invoke(ROOT/"time_machine.py","show",tracefile,"--at","4",exe=sys.executable),
              "timeline","division by zero trace is accepted")
        # No relabeling, no malformed operations, no output even with fresh destinations.
        for n,bad in enumerate([raw.replace(b"DURIR 5",b"DURIR 4",1),
                                raw.replace(b"\ndiv\n",b"\ndiv 0\n",1),
                                raw.replace(b"\narg 0\n",b"\nrem\n",1),
                                b"DURIR 5 i64-checked\nfn main 0 1\nconst 42\nend\n"]):
            ir.write_bytes(bad)
            for verb in ["ir","run","shield"]:
                dest=wd/f"bad-{n}-{verb}.out"
                invoke(verb,ir,"--out",dest,reject=True)
                check(not dest.exists(),"refusal",f"{n}/{verb}")
        src.write_text("int main(){return (9223372036854775807+1)%0;}")
        check(js("run",src)["trap"]["kind"]=="overflow","first_error","left trap beats zero remainder")
        src.write_text("int main(){return 0%(9223372036854775807+1);}")
        check(js("run",src)["trap"]["kind"]=="overflow","first_error","right trap beats remainder")
        for extra in [["--arg","9223372036854775808"],["--arg","-9223372036854775809"],
                      ["--fuel","1000001"],["--trace","4097"]]:
            invoke("run",src,*extra,reject=True)
            check(True,"refusal",str(extra))
        ir.write_bytes(raw)
        out.write_bytes(b"keep")
        invoke("run",ir,"--out",out,reject=True)
        check(out.read_bytes()==b"keep","refusal","valid no clobber")
        for i,code in enumerate(["return 6*7;","int x=42;return x;",
                                 "if(1==1){return 42;}else{return 1;}",
                                 "if(1==1){if(2==2){return 42;}else{return 2;}}else{return 1;}"],1):
            src.write_text("int main(){"+code+"}")
            both=invoke("ir",src)
            check(both.startswith(f"DURIR {i} ".encode()) and both==invoke("ir",src,exe=reference),
                  "legacy",f"IR{i} bytes")
        for lang,suffix,good,bad in [
            ("c","c","int64_t main(void){return -7 / 3;}",
             ["int64_t main(void){return 1 / 0;}",
              "int64_t main(void){return (-2147483647-1) / -1;}",
              "int64_t main(void){return (-2147483647-1) % -1;}"]),
            ("rust","rs","fn main()->i64 { (-7i64).checked_div(3i64).unwrap() }",
             ["fn main()->i64 { 7i64/3i64 }","fn main()->i64 { 7i64%3i64 }",
              "fn main()->i64 { 7i64.checked_rem(3i64).unwrap_or(0i64) }"]),
        ]:
            foreign=wd/f"foreign.{suffix}"; foreign.write_text(good)
            src.write_bytes(invoke("import-source",foreign,"--from",lang))
            check(js("run",src)["value"]=="-2","import",lang)
            for code in bad:
                foreign.write_text(code)
                invoke("import-source",foreign,"--from",lang,reject=True)
                check(True,"import",lang+" refusal "+code)
        for lang,suf,code in [
            ("rust","rs","fn main()->i64 { 7i64.checked_rem(0i64).unwrap() }"),
            ("c","c","int64_t f(int64_t a,int64_t b){return a%b;} int64_t main(void){return f(1,0);}"),
        ]:
            foreign=wd/f"foreign.{suf}"; foreign.write_text(code)
            src.write_bytes(invoke("import-source",foreign,"--from",lang))
            check(js("run",src)["trap"]["kind"]=="division_by_zero","import",lang+" imported trap")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path)
    p.add_argument("--reference",type=Path,required=True)
    opt=p.parse_args()
    counts=run_all(opt.genesis.resolve(strict=True),opt.reference.resolve(strict=True))
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"signed i64 IR5, not machine certification"},sort_keys=True))
