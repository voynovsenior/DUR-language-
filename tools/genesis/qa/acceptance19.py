#!/usr/bin/env python3
"""Independent bounded one-type-parameter Genesis i64 specialization checks."""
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
VALS=[MIN,-7,-1,0,1,7,MAX]
CASES=[
    ("T id<T>(T a){return a;} int main(){return id::<int>(42);}",
     "int id(int a){return a;} int main(){return id(42);}",42),
    ("T id<T>(T a){return a;} int main(){return id(42);}",
     "int id(int a){return a;} int main(){return id(42);}",42),
    ("T id<T>(int unused,T a){return a;} int main(){return id::<int64>(0,42);}",
     "int id(int unused,int a){return a;} int main(){return id(0,42);}",42),
    ("T id<T>(T a){T x=a;return x;} int main(){return id::<int>(42);}",
     "int id(int a){int x=a;return x;} int main(){return id(42);}",42),
    ("T id<T>(T a){auto x=a;return x;} int main(){return id(42);}",
     "int id(int a){int x=a;return x;} int main(){return id(42);}",42),
    ("T choose<T>(T a,T b,int c){if(c==0){return a;}else{return b;}} int main(){return choose::<int>(42,11,0);}",
     "int choose(int a,int b,int c){if(c==0){return a;}else{return b;}} int main(){return choose(42,11,0);}",42),
    ("T id<T>(T a){return a;} T forward<T>(T x){return id(x);} int main(){return forward(42);}",
     "int id(int a){return a;} int forward(int x){return id(x);} int main(){return forward(42);}",42),
    ("int value<T>(T ignored,int v){return v+2;} int main(){return value::<int>(0,40);}",
     "int value(int ignored,int v){return v+2;} int main(){return value(0,40);}",42),
    ("T unused<T>(T x){return x;} int main(){return 42;}",
     "int unused(int x){return x;} int main(){return 42;}",42),
    ("T pick<T>(T a,T b,int c){if(c==0||c==1){return a;}else{return b;}} int main(){return pick(42,0,1);}",
     "int pick(int a,int b,int c){if(c==0||c==1){return a;}else{return b;}} int main(){return pick(42,0,1);}",42),
    ("int shift<T>(T ignored,int a,int b){return a<<b;} int main(){return shift::<int>(0,21,1);}",
     "int shift(int ignored,int a,int b){return a<<b;} int main(){return shift(0,21,1);}",42),

]
# Each rejection case includes the attempted narrowing and whether ordinary
# DUR frontend must reject it as intrinsically ill-typed.
BAD=[
    ("T id<T>(T x){return 0;} int main(){return id::<int>(42);}",True,"return mismatches T before substitution"),
    ("T bad<T>(T x){return 0;} int main(){return 42;}",True,"dead original declaration ill-typed"),
    ("T add<T>(T x){return x+1;} int main(){return add::<int>(42);}",True,"T has no numeric trait before substitution"),
    ("T id<T>(T x){T y=0;return y;} int main(){return id::<int>(42);}",True,"generic local mismatch before substitution"),
    ("T id<T>(T x){return x;} int main(){return id::<bool>(42);}",True,"explicit type mismatch"),
    ("T id<T>(T x){return x;} int main(){return id::<int,bool>(42);}",True,"wrong generic arity"),
    ("T keep<T,U>(T x,U y){return x;} int main(){return keep::<int,int>(42,0);}",False,"two generic parameters"),
    ("T id<T>(T x){return x;} int main(){return id::<bool>(true)==true;}",True,"boolean result out of profile"),
    ("int ignore<T>(T x){return 42;} int main(){return ignore::<bool>(true);}",False,"valid ordinary bool explicit instantiation"),
    ("int ignore<T>(T x){return 42;} int main(){return ignore(true);}",False,"valid ordinary bool inferred instantiation"),
    ("int ignore<T>(T x){return 42;} int dead(){return ignore::<bool>(true);} int main(){return 0;}",False,"dead bool explicit instantiation"),
    ("int ignore<T>(T x){return 42;} int dead(){return ignore(true);} int main(){return 0;}",False,"dead bool inferred instantiation"),
    ("int ignore<T>(T x){return 42;} int main(){uint64 v=1;return ignore::<uint64>(v);}",False,"non-i64 explicit instantiation"),
    ("int ignore<T>(T x){return 42;} int main(){uint64 v=1;return ignore(v);}",False,"non-i64 inferred instantiation"),
    ("T id<T>(T x){return x;} T forward<T>(T x){return id::<T>(x);} int main(){return forward::<int>(42);}",True,"explicit unresolved type parameter"),
    ("trait Ready{} impl Ready for int{} T id<T:Ready>(T x){return x;} int main(){return id::<int>(42);}",False,"trait bound"),
    ("struct Box<T>{T item;} T id<T>(T x){return x;} int main(){return id::<int>(42);}",False,"generic record"),
    ("T id<T>(T x){mut T local=x;return local;} int main(){return id::<int>(42);}",False,"mutable generic local"),
    ("T id<T>(T x){return x;} int id(int a){return a;} int main(){return id(42);}",True,"name collision"),
    ("T recurse<T>(T x){return recurse(x);} int main(){return recurse::<int>(42);}",True,"recursive cycle"),
    ("T a<T>(T x){return b(x);} T b<T>(T x){return a(x);} int main(){return a::<int>(42);}",True,"mutual cycle"),
    ("T id<T>(T x){return x;} int main(){return id::<int>(true);}",True,"mismatch at concrete use"),
    ("T id<T>(T x){return x;} int main(){int id=42;return id::<int>(42);}",True,"local name collision"),
    ("int main<T>(T x){return 0;}",True,"generic main"),
    ("int bad<T>(int x){return x;} int main(){return bad::<int>(42);}",True,"generic not direct parameter"),
]

def structural(wire):
    return [" ".join(x.split()[:2]+x.split()[4:]) if x.startswith("fn ") else x
            for x in wire.decode().splitlines()]


def qualify(binary,reference=None,legacy=None,oldlegacy=None,cc="cc",rustc="rustc",baseline_only=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); src=root/"sample.dur"; other=root/"concrete.dur"
        def invoke(*args,exe=binary):
            return subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
        def run(*args,exe=binary,deny=False):
            p=invoke(*args,exe=exe)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{args}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def vm(path,*args):return json.loads(run("run",path,*args))
        if baseline_only:
            src.write_text(CASES[0][0]);run("ir",src,deny=True)
            check(True,"baseline","generic source previously rejected")
            return counts
        for i,(generic,concrete,expected) in enumerate(CASES):
            src.write_text(generic);other.write_text(concrete)
            if legacy:
                check(invoke("check",src,exe=legacy).returncode==0,"frontend","originalgeneric "+str(i))
            raw=run("ir",src)
            check(structural(raw)==structural(run("ir",other)),"wire",i)
            check(run("ir",src)==raw,"wire","deterministic specialized names")
            check(vm(src)["value"]==str(expected),"vm",i)
            ir=root/f"generic-{i}.durir";ir.write_bytes(raw)
            check(run("ir",ir)==raw and vm(ir)["value"]==str(expected),"wire","canonical roundtrip")
            output=root/f"recover-{i}.dur"
            run("recover",ir,"--out",output)
            check(b"<T>" not in output.read_bytes() and b"::<" not in output.read_bytes() and
                  structural(run("ir",output))==structural(raw),"recovery","specialized int source")
            check(vm(output)["value"]==str(expected),"recovery","specialized result")
            for lang,suffix,compiler in [("c","c",cc),("rust","rs",rustc),("python","py",None)]:
                # The ordinary export must be equivalent after specialization.
                native=root/f"generic_{i}_{lang}.{suffix}"
                run("convert",src,"--to",lang,"--out",native)
                if compiler:
                    dest=root/f"native_{i}_{lang}"
                    options=["-std=c11","-fsanitize=undefined","-fno-sanitize-recover=all"] if lang=="c" else ["--crate-name","generic_fixture"]
                    run(native,*options,"-o",dest,exe=compiler);cmd=[dest]
                else:cmd=[sys.executable,native]
                check(run(*cmd[1:],exe=cmd[0])==f"{expected}\n".encode(),"native",(i,lang))
        # Broad signed boundary grid through an original generic and its concrete oracle.
        src.write_text("T choose<T>(T a,T b,int c){if(c==0){return a;}else{return b;}} int main(){return 0;}")
        for a,b,flag in itertools.product(VALS,VALS,(0,1,-1)):
            answer=vm(src,"--function","choose","--arg",str(a),"--arg",str(b),"--arg",str(flag))
            check(answer["outcome"]=="returned" and answer["value"]==str(a if flag==0 else b),"vm",(a,b,flag))
        for program,front_reject,detail in BAD:
            src.write_text(program)
            if legacy:
                check((invoke("check",src,exe=legacy).returncode!=0)==front_reject,"frontend",detail)
            dest=root/"refused.durir"
            run("ir",src,"--out",dest,deny=True)
            check(not dest.exists(),"refusal",detail)
        # One valid parameter can appear several times; enforce pre-existing
        # scalar operand and call depth limits after specialization.
        for n in (16,17):
            params=",".join(f"T p{i}" for i in range(n))
            args=",".join("42" if i==0 else "0" for i in range(n))
            src.write_text(f"T pick<T>({params}){{return p0;}} int main(){{return pick::<int>({args});}}")
            if n==16:check(vm(src)["value"]=="42","bounds","16 generic formals")
            else:run("ir",src,deny=True);check(True,"bounds","17 generic formals refused")
        for n in (31,32):
            functions="T f0<T>(T x){return x;}"+"".join(
                f"T f{i}<T>(T x){{return f{i-1}(x);}}" for i in range(1,n))
            src.write_text(functions+f"int main(){{return f{n-1}(42);}}")
            if n==31:check(vm(src)["value"]=="42","bounds","depth32 admitted")
            else:run("ir",src,deny=True);check(True,"bounds","depth33 refused")
        for n in (127,128):
            functions="".join(f"T f{i}<T>(T x){{return x;}}" for i in range(n))
            src.write_text(functions+"int main(){return f0(42);}")
            if n==127:
                check(vm(src)["value"]=="42","bounds","128 total declarations admitted")
                check(sum(row.startswith(b"fn ") for row in run("ir",src).splitlines())==128,
                      "bounds","all declarations checked retained")
            else:run("ir",src,deny=True);check(True,"bounds","129 declarations refused")
        # Old deterministic checker remains unchanged, even though Genesis
        # now admits the narrow specialization; compare status+full output.
        if legacy and oldlegacy:
            for body in [CASES[0][0],CASES[5][0],"int main(){return 42;}"]:
                src.write_text(body)
                for command in ("check","check-deterministic"):
                    before=invoke(command,src,exe=oldlegacy);after=invoke(command,src,exe=legacy)
                    check((before.returncode,before.stdout,before.stderr)==(after.returncode,after.stdout,after.stderr),
                          "legacy-frontend",command)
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
    p.add_argument("--legacy",type=Path);p.add_argument("--oldlegacy",type=Path)
    p.add_argument("--cc",default="cc");p.add_argument("--rustc",default="rustc")
    p.add_argument("--baseline-only",action="store_true")
    a=p.parse_args()
    if not a.baseline_only and not a.reference:p.error("--reference required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,
                   a.legacy.resolve(strict=True) if a.legacy else None,a.oldlegacy.resolve(strict=True) if a.oldlegacy else None,
                   a.cc,a.rustc,a.baseline_only)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"bounded Genesis i64 specialization, not general generics"},sort_keys=True))
