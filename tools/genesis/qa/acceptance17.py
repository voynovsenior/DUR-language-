#!/usr/bin/env python3
"""Independent terminal logical condition checks; finite native validation only."""
import argparse
import collections
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

MIN=-(1<<63)
MAX=(1<<63)-1
VALS=[MIN,-2,-1,0,1,2,MAX]
ATOMS={
    "neg":"a < 0",
    "zero":"b == 0",
    "greater":"a > b",
    "equal":"a == b",
    "div":"1 / b > 0",
    "shift":"a << b == 0",
    "overflow":"9223372036854775807 + 1 == 0",
}
# Independent evaluator of the small source-generated Boolean trees; count
# only the comparison instructions that are logically visited. Not/And/Or
# are expected to introduce no runtime opcode cost themselves.
def atom(name,a,b):
    if name=="neg": return a<0,4
    if name=="zero": return b==0,4
    if name=="greater": return a>b,4
    if name=="equal": return a==b,4
    if name=="div":
        if b==0: return "division_by_zero",3
        return (b==1),6
    if name=="shift":
        if not 0<=b<64: return "invalid_shift",3
        value=a*(2**b)
        if not MIN<=value<=MAX: return "overflow",3
        return value==0,6
    if name=="overflow": return "overflow",3
    raise AssertionError(name)


def evaluate(tree,a,b):
    if isinstance(tree,str): return atom(tree,a,b)
    op,*args=tree
    x,cost=evaluate(args[0],a,b)
    if type(x) is str:return x,cost
    if op=="!":return not x,cost
    if (op=="&&" and not x) or (op=="||" and x):return x,cost
    y,more=evaluate(args[1],a,b)
    return y,cost+more


def expression(tree):
    if isinstance(tree,str):return "("+ATOMS[tree]+")"
    op,*args=tree
    if op=="!":return "(!"+expression(args[0])+")"
    return "("+expression(args[0])+op+expression(args[1])+")"


def source_condition(cond):
    return "if("+cond+"){return 11;}else{return 22;}"


def literal(n):
    return "(-9223372036854775807-1)" if n==MIN else str(n)


def structural(raw):
    return [" ".join(x.split()[:2]+x.split()[4:]) if x.startswith("fn ") else x
            for x in raw.decode().splitlines()]


def qualify(binary,reference=None,cc="cc",rustc="rustc",baseline_only=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); src=root/"sample.dur"; ir=root/"sample.durir"
        def run(*args,exe=binary,code=0):
            p=subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
            if p.returncode!=code or (code!=0 and (p.stdout or not p.stderr)):
                raise AssertionError(f"{args}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def vm(path,*args):return json.loads(run("run",path,*args))
        simple="int main(){if(1==1&&2==2){return 11;}else{return 22;}}"
        src.write_text(simple)
        if baseline_only:
            run("ir",src,code=1)
            check(True,"baseline","logical terminal condition previously unsupported")
            return counts
        # The existing wire branch language is reused, not a gratuitous version.
        parity=[
            (simple,"int main(){if(1==1){if(2==2){return 11;}else{return 22;}}else{return 22;}}"),
            ("int main(){if(1==1||2==2){return 11;}else{return 22;}}",
             "int main(){if(1==1){return 11;}else{if(2==2){return 11;}else{return 22;}}}"),
            ("int main(){if(!(1==1)){return 11;}else{return 22;}}",
             "int main(){if(1==1){return 22;}else{return 11;}}"),
        ]
        for with_logic,expanded in parity:
            src.write_text(with_logic); actual=run("ir",src)
            src.write_text(expanded); expected=run("ir",src)
            check(structural(actual)==structural(expected),"wire","same explicit terminal tree")
        trees=[("&&",a,b) for a,b in itertools.product(ATOMS,repeat=2)]
        trees += [("||",a,b) for a,b in itertools.product(ATOMS,repeat=2)]
        trees += [("!",a) for a in ATOMS]
        trees += [("&&",("||","neg","zero"),("!","shift")),
                  ("||","neg",("&&","zero","overflow")),
                  ("!",("&&","div",("||","equal","shift"))),
                  ("&&",("!","zero"),("||","equal","div")),
                  ("||",("!",("&&","neg","zero")),("&&","shift","div"))]
        # Batch to stay well below 128 functions and 256KiB wire cap.
        for start in range(0,len(trees),24):
            subset=trees[start:start+24]
            program="".join(f"int f{i}(int a,int b){{{source_condition(expression(tree))}}}\n"
                            for i,tree in enumerate(subset))+"int main(){return 0;}"
            src.write_text(program); raw=run("ir",src); ir.write_bytes(raw)
            check(run("ir",ir)==raw,"wire","canonical roundtrip")
            for i,tree in enumerate(subset):
                fn=f"f{i}"
                plan=json.loads(run("shield",ir,"--function",fn))
                for a,b in itertools.product(VALS,VALS):
                    expected,fuel=evaluate(tree,a,b)
                    flags=("--function",fn,"--arg",str(a),"--arg",str(b),"--trace","128")
                    result=vm(ir,*flags)
                    check(result==vm(src,*flags),"trace","source/IR exact")
                    if type(expected) is str:
                        check(result["outcome"]=="trapped" and result["trap"]["kind"]==expected and
                              result["trace"][-1]["phase"]=="before","vm",(tree,a,b,expected))
                    else:
                        fuel+=2
                        check(result["outcome"]=="returned" and result["value"]==str(11 if expected else 22),
                              "vm",(tree,a,b,expected))
                    check(result["fuel_used"]==fuel and fuel<=plan["max_fuel"],"fuel",(tree,a,b,fuel))
        # Unparenthesized syntax validates parser precedence independently.
        cases=[
            ("a < 0 || b == 0 && a > b",("||","neg",("&&","zero","greater"))),
            ("!(a < 0) && b == 0 || a == b",("||",("&&",("!","neg"),"zero"),"equal")),
            ("a < 0 && (b == 0 || 1 / b > 0)",("&&","neg",("||","zero","div"))),
            ("!(a < 0 || b == 0) && a << b == 0",("&&",("!",("||","neg","zero")),"shift")),
        ]
        for cond,tree in cases:
            src.write_text("int pick(int a,int b){"+source_condition(cond)+"} int main(){return 0;}")
            for a,b in itertools.product(VALS,VALS):
                expected,_=evaluate(tree,a,b)
                result=vm(src,"--function","pick","--arg",str(a),"--arg",str(b))
                check(result["trap"]["kind"]==expected if type(expected) is str else
                      result["value"]==str(11 if expected else 22),"precedence",(cond,a,b))
        # Branch continuations containing calls/traps remain lazy and execute
        # at most once despite duplication into the canonical tree.
        src.write_text("int effect(int x){return 84/x;} int pick(int a,int b){if(a==0||b==0){return effect(2);}else{return effect(0);}} int main(){return pick(0,0);}")
        result=vm(src,"--trace","128")
        check(result["value"]=="42" and sum(e["function"]=="effect" and e["pc"]==0 and e["phase"]=="before" for e in result["trace"])==1,
              "continuation","one selected call")
        trap=vm(src,"--function","pick","--arg","1","--arg","2","--trace","128")
        check(trap["trap"]["kind"]=="division_by_zero" and trap["trap"]["function"]=="effect",
              "continuation","selected branch trap propagated")
        src.write_text("int probe(int x){return 1/x;} int pick(int a){if(a==0||probe(a)>0){return 11;}else{return 22;}} int main(){return pick(0);}")
        report=vm(src,"--trace","128")
        check(report["value"]=="11" and not any(e["function"]=="probe" for e in report["trace"]),
              "continuation","skipped condition call")
        # Real generated exporters, including skipped faults and visited traps.
        fixtures=[
            (("&&","neg","div"),0,0),(("&&","neg","div"),-1,0),
            (("||","zero","shift"),1,0),(("||","zero","shift"),1,-1),
            (("||","neg",("&&","zero","overflow")),-1,0),
            (("||","neg",("&&","zero","overflow")),1,0),
            (("!",("||","neg","equal")),2,1),
            (("&&","greater",("!","equal")),2,1),
        ]
        for i,(tree,a,b) in enumerate(fixtures):
            src.write_text("int pick(int a,int b){"+source_condition(expression(tree))+"}"
                           f"int main(){{return pick({literal(a)},{literal(b)});}}")
            expected,_=evaluate(tree,a,b)
            for lang,suffix,compiler in [("c","c",cc),("rust","rs",rustc),("python","py",None)]:
                code=root/f"fixture_{i}_{lang}.{suffix}"
                run("convert",src,"--to",lang,"--out",code)
                if compiler:
                    dest=root/f"native_{i}_{lang}"
                    options=["-std=c11","-fsanitize=undefined","-fno-sanitize-recover=all"] if lang=="c" else ["--crate-name","logical_fixture"]
                    run(code,*options,"-o",dest,exe=compiler); cmd=[dest]
                else: cmd=[sys.executable,code]
                process=subprocess.run(cmd,cwd=root,capture_output=True,timeout=60)
                if type(expected) is str:
                    check(process.returncode==1 and not process.stdout and b"arithmetic trap" in process.stderr and
                          b"runtime error:" not in process.stderr,"native",(lang,tree,expected))
                else:
                    check(process.returncode==0 and process.stdout==f"{11 if expected else 22}\n".encode() and
                          b"runtime error:" not in process.stderr,"native",(lang,tree,expected))
        # Terminal-only Boolean surface. No Boolean locals, return types,
        # expression truthiness, arithmetic on bool or arbitrary branch binding.
        bad=[
            "int main(){return 1==1&&2==2;}",
            "int main(){int x=1==1&&2==2;return x;}",
            "int main(){if(1&&2){return 1;}else{return 0;}}",
            "int main(){if(!1){return 1;}else{return 0;}}",
            "int main(){if(true&&1==1){return 1;}else{return 0;}}",
            "int main(){if(!false){return 1;}else{return 0;}}",
            "int main(){if((1<2)==(2<3)){return 1;}else{return 0;}}",
            "int main(){if((1==1&&2==2)+1==2){return 1;}else{return 0;}}",
            "int main(){if(1==1&&2==2){int x=4;return x;}else{return 0;}}",
        ]
        for source in bad:
            src.write_text(source)
            out=root/"invalid.out"
            run("ir",src,"--out",out,code=1)
            check(not out.exists(),"refusal",source)
        # 16 actual branch decisions accepted, 17 refused even without code size
        # blowup. Repeated OR pairs duplicate true continuation; a large leaf
        # forces instruction expansion beyond the cap at depth 16.
        for n in (16,17):
            cond="&&".join(["(1==1)"]*n)
            src.write_text("int main(){"+source_condition(cond)+"}")
            if n==16: check(vm(src)["value"]=="11","limit","exact branch depth")
            else:
                run("ir",src,code=1); check(True,"limit","overdepth")
        condition="&&".join(["((1==1)||(2==2))"]*8)
        leaf="+".join(["1"]*32)
        src.write_text(f"int main(){{if({condition}){{return {leaf};}}else{{return 0;}}}}")
        out=root/"expanded.out"
        run("ir",src,"--out",out,code=1)
        check(not out.exists(),"limit","expansion cap prevents publication")
        if reference:
            for i,body in enumerate(["return 6*7;","int x=42;return x;",
                                     "if(1==1){return 42;}else{return 0;}",
                                     "if(1==1){if(2==2){return 42;}else{return 2;}}else{return 0;}",
                                     "return 84/2;","return ~0;","return -3>>1;"],1):
                src.write_text("int main(){"+body+"}")
                for args in [("ir",src),("run",src),*[( "convert",src,"--to",lang) for lang in ("c","rust","python")]]:
                    check(run(*args)==run(*args,exe=reference),"legacy",f"IR{i}: {args[0]}")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path);p.add_argument("--reference",type=Path)
    p.add_argument("--cc",default="cc");p.add_argument("--rustc",default="rustc")
    p.add_argument("--baseline-only",action="store_true")
    a=p.parse_args()
    if not a.baseline_only and not a.reference:p.error("--reference required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,
                   a.cc,a.rustc,a.baseline_only)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"terminal Boolean short circuit and finite native tests; no machine proof"},sort_keys=True))
