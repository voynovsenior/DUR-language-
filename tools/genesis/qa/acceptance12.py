#!/usr/bin/env python3
"""Independent IR6 two's-complement scalar bitwise checks; no shift admission."""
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
MASK = (1 << 64) - 1
VALUES = [MIN, MIN+1, -0x5555555555555555, -2, -1, 0, 1, 2, 0x5555555555555555, MAX]
FUNCTIONS = {"both": ("a&b", "bitand"), "either": ("a|b", "bitor"),
             "different": ("a^b", "bitxor"), "invert": ("~a", "bitnot")}


def signed(bits):
    bits &= MASK
    return bits if bits <= MAX else bits - (1 << 64)


def oracle(fn,a,b):
    x,y = a&MASK, b&MASK
    return signed({"both":x&y,"either":x|y,"different":x^y,"invert":x^MASK}[fn])


def literal(n):
    return "(-9223372036854775807-1)" if n==MIN else str(n)


def qualify(binary,reference,cc,rustc):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        src=wd/"sample.dur"; ir=wd/"sample.durir"
        funcs="".join(f"int {fn}(int a,int b){{return {expr};}}\n" for fn,(expr,_) in FUNCTIONS.items())
        def run(*args,exe=binary,code=0):
            p=subprocess.run([exe,*args],cwd=wd,capture_output=True,timeout=60)
            if p.returncode!=code:
                raise AssertionError(f"{args}: {p.returncode} {p.stderr[:500]!r}")
            if code!=0 and (p.stdout or not p.stderr): raise AssertionError("refusal was not clean")
            return p.stdout
        def vm(path,*args): return json.loads(run("run",path,*args))
        src.write_text(funcs+"int main(){return invert(0,0);}\n")
        raw=run("ir",src); ir.write_bytes(raw)
        check(raw.startswith(b"DURIR 6 i64-checked\n") and all(("\n"+op+"\n").encode() in raw for _,op in FUNCTIONS.values()),"wire","canonical IR6 header and ops")
        check(run("ir",ir)==raw,"wire","byte stable encode/decode")
        for (fn,a,b) in itertools.product(FUNCTIONS,VALUES,VALUES):
            flags=("--function",fn,"--arg",str(a),"--arg",str(b),"--trace","16")
            got=vm(ir,*flags); want=oracle(fn,a,b)
            check(got["outcome"]=="returned" and got["value"]==str(want),"vm",(fn,a,b,want))
            check(got==vm(src,*flags),"trace","source and wire equal")
            fuel=2 if fn=="invert" else 3
            check(got["fuel_used"]==fuel,"fuel",fn)
            check(vm(ir,*flags,"--fuel",str(fuel-1))["trap"]["kind"]=="fuel_exhausted","fuel","bounded before op")
        plan=json.loads(run("shield",ir,"--function","both"))
        check(plan["max_fuel"]==3 and plan["max_frame_stack"]==2,"shield","binary fuel and stack")
        plan=json.loads(run("shield",ir,"--function","invert"))
        check(plan["max_fuel"]==2 and plan["max_frame_stack"]==1,"shield","unary fuel and stack")
        tracefile=wd/"trace.json"
        tracefile.write_bytes(run("run",ir,"--function","invert","--arg","1","--arg","0","--trace","16"))
        timeline=Path(__file__).resolve().parents[1]/"time_machine.py"
        check(b"event 2 |" in run(timeline,"show",tracefile,"--at","2",exe=sys.executable),"timeline","new op trace")
        # Mixed flags, arithmetic and conditional evaluation retain first traps.
        for code,want in [("return (9223372036854775807+1)&0;","overflow"),
                          ("return 0|(7/0);","division_by_zero"),
                          ("if((1&1)==1){return ~0;}else{return 7/0;}",-1)]:
            src.write_text("int main(){"+code+"}")
            got=vm(src)
            check(got.get("trap",{}).get("kind")==want if isinstance(want,str) else got.get("value")==str(want),"mixed",code)
        # Real exported trusted source examples, including both sign-extremes.
        for i,(fn,a,b) in enumerate([( "both",MIN,MAX),("both",-1,MIN),
                                     ("either",MIN,MAX),("either",0,MAX),
                                     ("different",MIN,MAX),("different",-1,-1),
                                     ("invert",MIN,7),("invert",MAX,0)]):
            src.write_text(funcs+f"int main(){{return {fn}({literal(a)},{literal(b)});}}")
            expect=(str(oracle(fn,a,b))+"\n").encode()
            for lang,suffix,compiler in [("c","c",cc),("rust","rs",rustc),("python","py",None)]:
                path=wd/f"native_{i}_{lang}.{suffix}"
                run("convert",src,"--to",lang,"--out",path)
                if compiler:
                    dest=wd/f"target_{i}_{lang}"
                    extra=["-std=c11","-fsanitize=undefined","-fno-sanitize-recover=all"] if lang=="c" else ["--crate-name","ir6_smoke"]
                    run(path,*extra,"-o",dest,exe=compiler)
                    output=run(exe=dest)
                else: output=run(path,exe=sys.executable)
                check(output==expect,"native",(lang,fn,a,b))
        # Known unsupported shifts stay outside this profile.
        for code in ["return 1<<1;","return -1>>1;"]:
            src.write_text("int main(){"+code+"}")
            check(bool(subprocess.run([binary,"ir",src],cwd=wd,capture_output=True).returncode),"refusal",code)
        for malformed in [raw.replace(b"DURIR 6",b"DURIR 5",1),raw.replace(b"\nbitand\n",b"\nbitand 0\n",1),
                          b"DURIR 6 i64-checked\nfn main 0 1\nconst 42\nend\n"]:
            ir.write_bytes(malformed)
            check(bool(subprocess.run([binary,"check",ir],cwd=wd,capture_output=True).returncode),"refusal","wire")
            dest=wd/"invalid_output"
            run("ir",ir,"--out",dest,code=1)
            check(not dest.exists(),"refusal","no invalid destination")
        ir.write_bytes(raw)
        dest=wd/"existing_output"; dest.write_bytes(b"keep")
        run("ir",ir,"--out",dest,code=1)
        check(dest.read_bytes()==b"keep","refusal","no overwrite")
        # Previous profile outputs remain exactly byte-identical across the boundary.
        for i,body in enumerate(["return 6*7;","int x=42;return x;","if(1==1){return 42;}else{return 0;}",
                                 "if(1==1){if(2==2){return 42;}else{return 2;}}else{return 1;}","return 84/2;"],1):
            src.write_text("int main(){"+body+"}")
            check(run("ir",src)==run("ir",src,exe=reference),"legacy",f"IR{i} wire exact")
            for lang in ("c","rust","python"):
                args=("convert",src,"--to",lang)
                check(run(*args)==run(*args,exe=reference),"legacy",f"IR{i}/{lang} output exact")
    return counts


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path); p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--cc",default="cc"); p.add_argument("--rustc",default="rustc")
    a=p.parse_args()
    checks=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True),a.cc,a.rustc)
    print(json.dumps({"result":"passed","checks":checks,"total":sum(checks.values()),"scope":"IR6 finite signed bitwise, not machine certification"},sort_keys=True))
