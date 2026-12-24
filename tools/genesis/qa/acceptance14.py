#!/usr/bin/env python3
"""Independent restricted Python source importer / CPython differential.

Only the handwritten, pure fixtures below are executed by native CPython.
All rejection fixtures are passed to the importer as text only.
"""
import argparse
import collections
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIN = -(1 << 63)
MAX = (1 << 63)-1
VALS = [MIN,MIN+1,-0x5555555555555555,-2,-1,0,1,2,0x5555555555555555,MAX]
FUNCS = {
    "both": "return a & b",
    "either": "return a | b",
    "different": "return a ^ b",
    "invert": "return ~a",
    "precedence": "return a | b ^ a & b",
    "negative": "return ~~a ^ ~b",
    "compare": "if a & 1 == 0:\n    return ~b\nelse:\n    return a ^ b",
    "compare2": "if a | b < 0:\n    return a & b\nelse:\n    return ~a",
    "compare3": "if a ^ b != 0:\n    return ~a\nelse:\n    return b",
    "nested": "if a >= 0:\n    if b <= a:\n        return a ^ b\n    else:\n        return a & b\nelse:\n    if b > a:\n        return ~b\n    else:\n        return a | b",
}
CONST_CASES = [
    ("~0",-1),("~9223372036854775807",MIN),("~(-9223372036854775808)",MAX),
    ("~(-1)",0),("1 | 2 ^ 3 & 4",3),("1 ^ 3 & 1",0),("~~0",0),
    ("(-9223372036854775808) | 9223372036854775807",-1),
    ("(-9223372036854775808) ^ 9223372036854775807",-1),
]
BAD = [
    "def main():\n    return 1\n",
    "def main() -> 'int':\n    return 1\n",
    "def main() -> int:\n    x: str = 1\n    return x\n",
    "def main() -> int:\n    x = 1\n    return x\n",
    "def main() -> float:\n    return 1\n",
    "def fn(a: float) -> int:\n    return a\ndef main() -> int:\n    return 1\n",
    "def fn(a):\n    return a\ndef main() -> int:\n    return 1\n",
    "@cache\ndef main() -> int:\n    return 1\n",
    "import os\ndef main() -> int:\n    return 0\n",
    "from pathlib import Path\ndef main() -> int:\n    return 0\n",
    "def main() -> int:\n    print(1)\n    return 0\n",
    "def main() -> int:\n    return open('output', 'w')\n",
    "def main() -> int:\n    return eval('1')\n",
    "def main() -> int:\n    return 1 + 2\n",
    "def main() -> int:\n    return 1 - 2\n",
    "def main() -> int:\n    return 1 * 2\n",
    "def main() -> int:\n    return 1 / 2\n",
    "def main() -> int:\n    return 1 // 2\n",
    "def main() -> int:\n    return 1 % 2\n",
    "def main() -> int:\n    return 1 << 2\n",
    "def main() -> int:\n    return 1 >> 2\n",
    "def main() -> int:\n    return 9223372036854775808\n",
    "def main() -> int:\n    return -9223372036854775809\n",
    "def main() -> int:\n    return 1.0\n",
    "def main() -> int:\n    return 0x1\n",
    "def main() -> int:\n    return 1_000\n",
    "def main() -> int:\n    return 01\n",
    "def main() -> int:\n    return -(1)\n",
    "def main() -> int:\n    if 1:\n        return 2\n    else:\n        return 0\n",
    "def main() -> int:\n    if 1 == 1:\n        x: int = 2\n        return x\n    else:\n        return 0\n",
    "def main() -> int:\n    return later(1)\ndef later(a: int) -> int:\n    return a\n",
    "def main() -> int:\n\treturn 1\n",
    "def main() -> int:\n    return 1 # nonascii é\n",
    "def main() -> int:\n    return "+"("*40+"1"+")"*40+"\n",
    "def main() -> int:\n    return True\n",
    "def main() -> int:\n    return False & 1\n",
    "def main() -> int:\n    return None\n",
    "def main() -> int:\n    return 'string'\n",
    "def main() -> int:\n    return [1,2]\n",
    "def main() -> int:\n    return 1 and 2\n",
    "def main() -> int:\n    return 1 or 2\n",
    "def main() -> int:\n    return not 1\n",
    "def main() -> int:\n    return 1 & (2 == 2)\n",
    "def main() -> int:\n    return 1 == 2\n",
    "def main() -> int:\n    if 1 < 2 < 3:\n        return 1\n    else:\n        return 0\n",
    "def main() -> int:\n    if 1 == 1:\n        return 1\n",
    "def main() -> int:\n    a: int = 1\n    a: int = 2\n    return a\n",
    "def main() -> int:\n    return main()\n",
    "def main() -> int:\n    return unknown(1)\n",
    "def main(a: int=0) -> int:\n    return a\n",
    "def main(*a: int) -> int:\n    return 0\n",
    "def main() -> int:\n    return (lambda: 1)()\n",
    "def main() -> int:\n    for i in [1]:\n        return i\n    return 0\n",
    "def main() -> int:\n    return 1\n"*129,
    "#"+"x"*65537+"\ndef main() -> int:\n    return 0\n",
]

def qualify(binary,reference=None,baseline_only=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        foreign=root/"fixture.py"; src=root/"imported.dur"
        def run(*cmd,deny=False):
            p=subprocess.run(cmd,cwd=root,capture_output=True,timeout=60)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{cmd}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def lower(text,target=None,exe=binary,deny=False):
            foreign.write_text(text)
            args=[exe,"import-source",foreign,"--from","python"]
            if target: args.extend(["--out",target])
            return run(*args,deny=deny)
        def vm(path,fn,args=()):
            flags=[binary,"run",path,"--function",fn]
            for a in args: flags.extend(["--arg",str(a)])
            data=json.loads(run(*flags))
            check(data["outcome"]=="returned","vm","defined arithmetic")
            return int(data["value"])
        valid="def main() -> int:\n    return ~0\n"
        if baseline_only:
            lower(valid,deny=True); check(True,"baseline","no Python import support")
            return counts
        for bad in BAD:
            out=root/"invalid.dur"
            lower(bad,out,deny=True)
            check(not out.exists(),"refusal",bad[:100])
        check(not (root/"output").exists(),"refusal","foreign source never executed")
        src.write_bytes(b"keep")
        lower(valid,src,deny=True)
        check(src.read_bytes()==b"keep","refusal","no clobber")
        # No untrusted source is executed; below is exactly our pure fixture.
        text="\n".join(f"def {fn}(a: int, b: int) -> int:\n"+"\n".join("    "+line for line in body.splitlines()) for fn,body in FUNCS.items())+"\n"
        text+="\n".join(f"def lit_{i}() -> int:\n    return {expr}" for i,(expr,_) in enumerate(CONST_CASES))+"\n"
        text+="def helper(a: int, b: int) -> int:\n    x: int = a ^ b\n    return ~x\n"
        text+="def chained(a: int, b: int) -> int:\n    y: int = helper(a, b)\n    return y & a\n"
        text+="def main() -> int:\n    return chained(7, 3)\n"
        src.write_bytes(lower(text))
        expected=src.read_bytes()
        check(expected==lower(text),"wire","deterministic source conversion")
        ir=root/"imported.durir"; ir.write_bytes(run(binary,"ir",src))
        check(ir.read_bytes().startswith(b"DURIR 6 i64-checked\n"),"wire","IR6")
        check(ir.read_bytes()==run(binary,"ir",ir),"wire","canonical round trip")
        calls=[(fn,args,None) for fn,args in itertools.product(list(FUNCS)+["helper","chained"],itertools.product(VALS,VALS))]
        calls+=[(f"lit_{i}",(),want) for i,(_,want) in enumerate(CONST_CASES)]+[("main",(),None)]
        native=root/"native.py"
        native.write_text(text+"\n"+"\n".join(f"print({fn}({','.join(map(str,args))}))" for fn,args,_ in calls))
        observations=run(sys.executable,"-I",native).decode().splitlines()
        check(len(observations)==len(calls),"native","complete CPython outputs")
        for (fn,args,want),actual in zip(calls,observations):
            value=vm(src,fn,args)
            check(value==int(actual) and (want is None or value==want),"native",(fn,args,value,actual,want))
            check(vm(ir,fn,args)==value,"wire","source/IR same")
        # Existing C/Rust source import and old exporter behavior are byte stable.
        if reference:
            for lang,text in [("c","int64_t main(void){return ~1;}"),("rust","fn main()->i64{!1i64}")]:
                p=root/("previous.c" if lang=="c" else "previous.rs")
                p.write_text(text)
                args=["import-source",p,"--from",lang]
                check(run(binary,*args)==run(reference,*args),"legacy",lang+" imported bytes")
            for body in ["return 6*7;","return 84/2;","return ~0;"]:
                src.write_text("int main(){"+body+"}")
                for args in [("ir",src),("convert",src,"--to","c"),("convert",src,"--to","rust"),("convert",src,"--to","python")]:
                    check(run(binary,*args)==run(reference,*args),"legacy",str(args))
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path); p.add_argument("--reference",type=Path)
    p.add_argument("--baseline-only",action="store_true")
    a=p.parse_args()
    if not a.baseline_only and not a.reference: p.error("--reference required for full acceptance")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,a.baseline_only)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"bounded Python source import; finite signed i64 CPython oracle"},sort_keys=True))
