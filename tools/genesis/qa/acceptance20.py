#!/usr/bin/env python3
"""Independent typed IR8 scalar admission, execution and export smoke.
Only trusted handwritten source fixtures are compiled/executed natively.
"""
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
BOOL=[False,True]
PROGRAM="""
bool identity(bool a){ return a; }
bool invert(bool a){ return !a; }
bool less(int a,int b){ return a<b; }
bool equal(bool a,bool b){ return a==b; }
bool different(bool a,bool b){ return a!=b; }
bool choose(bool a,bool b,bool c){ if(c){return a;}else{return b;} }
bool chain(int a,int b){ bool first=less(a,b); bool second=identity(first); return invert(second); }
int decide(bool flag,int a,int b){ bool copy=identity(flag); if(copy){return a;}else{return b;} }
bool condition(int a,int b){ if(a==0||1/b>0){return true;}else{return false;} }
bool gate(bool ready,int b){ if(ready&&1/b>0){return true;}else{return false;} }
int main(){return decide(chain(7,3),42,11);}
"""


def arg(v):
    return str(v) if type(v) is int else "true" if v else "false"


def cell(v):
    return {"int":str(v)} if type(v) is int else {"bool":v}


def structure(raw):
    return [" ".join(x.split()[:2]+x.split()[4:]) if x.startswith("fn ") else x
            for x in raw.decode().splitlines()]


def qualify(binary,reference=None,cc="cc",rustc="rustc",go=None,llvm_bin=None,baseline_only=False,mutable_root_supported=False):
    counts=collections.Counter()
    def check(ok,category,detail):
        if not ok: raise AssertionError(f"{category}: {detail}")
        counts[category]+=1
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); src=root/"typed.dur"; ir=root/"typed.durir"
        def run(*args,exe=binary,deny=False):
            p=subprocess.run([exe,*args],cwd=root,capture_output=True,timeout=60)
            if (p.returncode!=0)!=deny or (deny and (p.stdout or not p.stderr)):
                raise AssertionError(f"{args}: {p.returncode} stdout={p.stdout[:400]!r} stderr={p.stderr[:500]!r}")
            return p.stdout
        def typed(*args,deny=False):
            return run("typed",*args,deny=deny)
        def vm(path,fn="main",values=(),*extra):
            flags=["--function",fn]
            for a in values:flags.extend(["--arg",arg(a)])
            data=json.loads(typed("run",path,*flags,*extra))
            check(data["profile"]=="genesis-typed-vm-v1","profile","typed VM")
            return data
        src.write_text(PROGRAM)
        if baseline_only:
            typed("ir",src,deny=True);check(True,"baseline","typed subcommand absent")
            return counts
        raw=typed("ir",src);ir.write_bytes(raw)
        check(raw.startswith(b"DURIR 8 i64-bool-checked\n") and b"\nbool true\n" in raw and b"\nnot\n" in raw,
              "wire","typed canonical header and ops")
        check(typed("ir",ir)==raw,"wire","byte-exact round trip")
        check(typed("check",ir).startswith(b"OK DURIR 8 i64-bool-checked"),"wire","typed check")
        caps=json.loads(typed("capabilities"))
        check(caps["format"]=="DURIR 8 i64-bool-checked" and caps["source_import"] is True and
              caps["machine_certification"] is False and caps["project_manager"] is True,
              "boundary","explicit typed mode limits")
        # A legacy consumer must not silently reinterpret new type tags.
        run("ir",ir,deny=True);run("run",ir,deny=True)
        check(True,"boundary","old CLI refuses typed wire")
        recovered=root/"recovered.dur";typed("recover",ir,"--out",recovered)
        check(structure(typed("ir",recovered))==structure(raw),"recovery","specialized typed syntax")
        cases=[]
        for a,b in itertools.product(BOOL,BOOL):
            cases += [("equal",(a,b),a==b),("different",(a,b),a!=b)]
            for c in BOOL:cases.append(("choose",(a,b,c),a if c else b))
        for a in BOOL:
            cases += [("identity",(a,),a),("invert",(a,),not a)]
        for a,b in itertools.product(VALS,VALS):
            cases += [("less",(a,b),a<b),("chain",(a,b),not (a<b))]
            for flag in BOOL:cases.append(("decide",(flag,a,b),a if flag else b))
        for a,b in itertools.product(VALS,VALS):
            expected=True if a==0 else "division_by_zero" if b==0 else b==1
            cases.append(("condition",(a,b),expected))
        for a,b in itertools.product(BOOL,VALS):
            expected=False if not a else "division_by_zero" if b==0 else b==1
            cases.append(("gate",(a,b),expected))
        cases.append(("main",(),42))
        for fn,args,want in cases:
            r=vm(src,fn,args,"--trace","128")
            wire=vm(ir,fn,args,"--trace","128")
            restore=vm(recovered,fn,args)
            check(r==wire,"trace","source/IR exact typed execution")
            if type(want) is str:
                check(r["outcome"]=="trapped" and r["trap"]["kind"]==want and
                      r["trace"][-1]["phase"]=="before","vm",(fn,args,want))
                check(restore["outcome"]=="trapped" and restore["trap"]["kind"]==want,"recovery","trap preserved")
            else:
                check(r["outcome"]=="returned" and r["value"]==cell(want),"vm",(fn,args,want,r))
                check(restore["outcome"]=="returned" and restore["value"]==cell(want),"recovery","value preserved")
            # Returned traces include explicit ret; traps consume the failed
            # operation. Budget exhaustion must happen before the final op.
            short=vm(ir,fn,args,"--fuel",str(r["fuel_used"]-1))
            check(short["outcome"]=="trapped" and short["trap"]["kind"]=="fuel_exhausted" and
                  short["fuel_used"]==r["fuel_used"]-1,"fuel",(fn,args))
        # Verify typed cells appear in real trace, not numeric encodings.
        t=vm(ir,"chain",(1,2),"--trace","128")
        check(any({"bool":True} in e.get("stack",[]) or {"bool":True} in e.get("locals",[]) for e in t["trace"]),
              "trace","bool true visible in typed cell")
        check(any({"int":"1"} in e.get("stack",[]) for e in t["trace"]),"trace","int and bool distinct")
        for fn,args,want_fuel in [("identity",(True,),2),("less",(1,2),4),("equal",(True,False),4)]:
            check(vm(ir,fn,args)["fuel_used"]==want_fuel,"fuel","explicit return metered")
        plan=json.loads(typed("shield",ir,"--function","identity"))
        check(plan["profile"]=="genesis-typed-shield-v1" and plan["max_fuel"]==2,"shield","typed leaf static bound")
        typed("shield",ir,"--function","identity","--budget","2")
        typed("shield",ir,"--function","identity","--budget","1",deny=True)
        check(True,"shield","exact vs insufficient static budget")
        for flags in [("--fuel","1000001"),("--trace","4097"),("--fuel","-1")]:
            typed("run",ir,*flags,deny=True);check(True,"refusal",flags)
        # Arguments must retain their exact declared type and canonical spelling.
        for fn,values in [("identity",["1"]),("identity",["True"]),("identity",["0"]),
                          ("less",["true","2"]),("less",["01","2"]),("less",["-0","2"]),
                          ("less",["+1","2"]),("identity",["false","true"]),("identity",[])]:
            flags=["--function",fn]
            for a in values:flags.extend(["--arg",a])
            typed("run",ir,*flags,deny=True);check(True,"refusal",(fn,values))
        # A bare typed comparison/Bool value is legal; scalar truthiness,
        # mixed equality, nonterminal lazy operands, and arithmetic on Bool are not.
        bad_sources=[
            "bool main(){return true;}",
            "int main(bool a){if(a){return 1;}else{return 0;}}",
            "int main(){return true;}",
            "int main(){if(1){return 1;}else{return 0;}}",
            "int main(){if(true==1){return 1;}else{return 0;}}",
            "bool f(bool a,bool b){return a<b;} int main(){return 0;}",
            "bool f(bool a,bool b){return (a&&b)==true;} int main(){return 0;}",
            "bool f(bool a){return a;} bool g(bool a,bool b){return f(a||b);} int main(){return 0;}",
            "int main(){bool a=true&&false;return 0;}",
            "int main(){bool a=1;return 0;}",
            "int main(){int a=true;return a;}",
            "int main(){return true+1;}",
            "int main(){if(!1){return 1;}else{return 0;}}",
            "bool f(bool a){return a;} int main(){if(f(1)){return 1;}else{return 0;}}",
            "int f(int a){return a;} int main(){return f(true);}",
            "bool f(bool a){return a;} int main(){return f(true);}",
            "T id<T>(T a){return a;} int main(){return id(42);}",
            "int main(){if(true){bool x=true;return 1;}else{return 0;}}",
        ]
        mutable_fixture="bool f(bool a){return a;} int main(){mut bool x=f(true);return 0;}"
        if mutable_root_supported:
            src.write_text(mutable_fixture)
            wire=typed("ir",src);ir.write_bytes(wire)
            check(vm(src)["value"]=={"int":"0"} and vm(ir)["value"]=={"int":"0"},"mutable-root","historical mutable root now admitted")
            scalar=root/"mutable-scalar.dur";scalar.write_text(mutable_fixture.replace("mut bool","bool"))
            check(structure(typed("ir",scalar))==structure(wire),"mutable-root","immutable equivalent scalar operations")
        else:bad_sources.append(mutable_fixture)
        for body in bad_sources:
            src.write_text(body);dest=root/"badout.durir"
            typed("ir",src,"--out",dest,deny=True)
            check(not dest.exists(),"refusal",body)
        # Exact independent hand-authored canonical wire.
        manual=b"DURIR 8 i64-bool-checked\nfn main 0 1 i64\nconst 42\nret\nend\nfn pred 2 3 bool x:i64\narg 0\nconst 0\nlt\nret\nend\n"
        ir.write_bytes(manual)
        check(typed("ir",ir)==manual and vm(ir)["value"]=={"int":"42"} and vm(ir,"pred",(-1,))["value"]=={"bool":True},
              "wire","manual canonical admitted")
        malformed=[
            manual.replace(b"DURIR 8",b"DURIR 7",1),
            manual.replace(b"i64-bool-checked",b"i64-checked",1),
            manual.replace(b"fn main 0 1 i64",b"fn main 0 1 bool",1),
            manual.replace(b"fn main 0 1 i64",b"fn main 0 1 i64 x:bool",1),
            manual.replace(b"fn pred 2 3 bool x:i64",b"fn pred 2 3 bool x:bool",1),
            manual.replace(b"const 42",b"bool true",1),
            manual.replace(b"const 42",b"const +42",1),
            manual.replace(b"fn main 0 1",b"fn main 00 1",1),
            manual.replace(b"const 42",b"bool 1",1),
            manual.replace(b"const 42",b"const 42\nbool true",1),
            manual.replace(b"const 42\nret",b"const 42",1),
            manual.replace(b"lt\nret",b"add\nret",1),
            manual.replace(b"arg 0",b"arg 1",1),
            manual.replace(b"fn pred 2 3 bool x:i64",b"fn pred 2 3 bool x:i64 x:i64",1),
            manual[:-1],
        ]
        # Wrong typed local and call argument, mixed equality and branch
        # truthiness; all use valid noncrossing terminal boundaries.
        prefix=b"DURIR 8 i64-bool-checked\nfn main 0 1 i64\n"
        for ops in [
            b"bool true\nconst 1\neq\nret\n",
            b"bool true\nbind 0\nlocal 0\nret\n",
            b"const 1\nbrfalse 4\nconst 1\nret\nconst 2\nret\n",
            b"const 1\nnot\nret\n",
            b"bool true\nbool false\nadd\nret\n",
        ]:
            malformed.append(prefix+ops+b"end\n")
        malformed.append(prefix+b"const 1\ncall 1\nret\nend\nfn other 2 3 i64 x:bool\nconst 0\nret\nend\n")
        for bad in malformed:
            ir.write_bytes(bad);dest=root/"badout.durir"
            typed("ir",ir,"--out",dest,deny=True)
            check(not dest.exists(),"wire-refusal",bad[:80])
        ir.write_bytes(manual)
        dest=root/"existing.durir";dest.write_bytes(b"keep")
        typed("ir",ir,"--out",dest,deny=True);check(dest.read_bytes()==b"keep","wire-refusal","no clobber")
        # Independent resource boundaries for typed tree, formal and module limits.
        for n in (16,17):
            body="return 42;"
            for _ in range(n):body="if(x){"+body+"}else{return 0;}"
            src.write_text("int deep(bool x){"+body+"} int main(){return deep(true);}")
            if n==16:check(vm(src)["value"]=={"int":"42"},"bounds","typed depth16")
            else:typed("ir",src,deny=True);check(True,"bounds","typed depth17 refused")
            params=",".join(f"bool p{i}" for i in range(n))
            src.write_text(f"bool pick({params}){{return p0;}} int main(){{return 0;}}")
            if n==16:check(vm(src,"pick",(True,)*n)["value"]=={"bool":True},"bounds","typed 16 params")
            else:typed("ir",src,deny=True);check(True,"bounds","typed 17 params refused")
        for n in (127,128):
            src.write_text("".join(f"bool f{i}(bool x){{return x;}}" for i in range(n))+"int main(){return 42;}")
            if n==127:
                check(sum(row.startswith(b"fn ") for row in typed("ir",src).splitlines())==128,"bounds","typed 128 functions")
            else:typed("ir",src,deny=True);check(True,"bounds","typed 129 functions refused")
        # Typed mode cannot silently fall back to source-only import/proof.
        foreign=root/"typed_foreign.c";foreign.write_text("int64_t main(void){return 1;}")
        typed("import-source",foreign,"--from","c",deny=True)
        check(True,"boundary","typed source import not provided")
        # Native C/Rust/Python/Go output: main is i64; all typed values
        # are internal or returned by checked pure calls. Never execute foreign
        # source outside these self-authored trusted fixtures.
        natives=[
            ("bool pick(bool a){return !a;} int main(){if(pick(false)){return 42;}else{return 0;}}",42),
            ("bool equal(bool a,bool b){return a==b;} int main(){bool a=true; if(equal(a,false)){return 1;}else{return 42;}}",42),
            ("bool less(int a,int b){return a<b;} int main(){if(less(-7,1)){return 42;}else{return 0;}}",42),
            ("bool gate(bool a,int b){if(a&&1/b>0){return true;}else{return false;}} int main(){if(gate(false,0)){return 1;}else{return 42;}}",42),
            ("bool gate(bool a,int b){if(a&&1/b>0){return true;}else{return false;}} int main(){if(gate(true,0)){return 1;}else{return 42;}}","trap"),
            ("int main(){bool a=false; if(a||1/0==0){return 1;}else{return 0;}}","trap"),
            ("int main(){bool a=true; if(a||1/0==0){return 42;}else{return 0;}}",42),
            ("bool step(int a,int b){return (a<<b)==0;} int main(){if(step(1,64)){return 1;}else{return 0;}}","trap"),
        ]
        languages=[("c","c",cc),("rust","rs",rustc),("python","py",None)]
        if go:languages.append(("go","go",go))
        for i,(text,want) in enumerate(natives):
            src.write_text(text)
            for lang,suffix,compiler in languages:
                code=root/f"fixture_{i}_{lang}.{suffix}"
                typed("convert",src,"--to",lang,"--out",code)
                if compiler:
                    dest=root/f"bin_{i}_{lang}"
                    options=["-std=c11","-fsanitize=undefined","-fno-sanitize-recover=all"] if lang=="c" else ["--crate-name","typed_fixture"]
                    if lang=="go":run("build","-o",dest,code,exe=compiler)
                    else:run(code,*options,"-o",dest,exe=compiler)
                    cmd=[dest]
                else:cmd=[sys.executable,code]
                process=subprocess.run(cmd,cwd=root,capture_output=True,timeout=60)
                if want=="trap":
                    check(process.returncode==1 and not process.stdout and b"runtime error:" not in process.stderr and
                          b"arithmetic trap" in process.stderr,"native",(lang,i,process.stderr[:300]))
                else:
                    check(process.returncode==0 and process.stdout==f"{want}\n".encode() and
                          b"runtime error:" not in process.stderr,"native",(lang,i,process.stderr[:300]))
        # LLVM typed ABI textual smoke and optional real native object.
        src.write_text("bool flip(bool x){return !x;} bool less(int a,int b){return a<b;} int choose(bool b){if(b){return 42;}else{return 0;}} int main(){return choose(flip(false));}")
        for target in ("arm64-macos","arm64-linux","x86_64-linux"):
            ll=typed("llvm",src,"--target",target)
            check(b"dur8_flip" in ll and b"dur8_choose" in ll,"llvm","typed symbol ABI")
            if llvm_bin:
                path=root/f"{target}.ll";path.write_bytes(ll)
                run("-passes=verify","-disable-output",path,exe=llvm_bin/"opt")
                obj=root/f"{target}.o"
                run("-O2","-filetype=obj","-relocation-model=pic",path,"-o",obj,exe=llvm_bin/"llc")
                check(obj.stat().st_size>0,"llvm",target+" object generation")
                if target=="x86_64-linux" and sys.platform.startswith("linux"):
                    harness=root/"typed_abi.c";harness.write_text("""
#include <stdint.h>
extern int32_t dur8_flip(uint8_t,uint8_t*);
extern int32_t dur8_less(int64_t,int64_t,uint8_t*);
extern int32_t dur8_choose(uint8_t,int64_t*);
int main(void) {
 uint8_t out=9;
 if(dur8_flip(0,&out)!=0||out!=1)return 1;
 if(dur8_flip(1,&out)!=0||out!=0)return 2;
 out=9;
 if(dur8_flip(2,&out)!=1||out!=9)return 3;
 if(dur8_less(-1,0,&out)!=0||out!=1)return 4;
 int64_t value=9;
 if(dur8_choose(1,&value)!=0||value!=42)return 5;
 value=9;
 if(dur8_choose(255,&value)!=1||value!=9)return 6;
 return 0;
}
""")
                    exe=root/"typed_abi";run(harness,obj,"-o",exe,exe=cc);run(exe=exe)
                    check(True,"llvm","native typed Boolean ABI")
        if reference:
            for i,body in enumerate(["return 6*7;","int x=42;return x;",
                                     "if(1==1){return 42;}else{return 0;}",
                                     "if(1==1){if(2==2){return 42;}else{return 2;}}else{return 0;}",
                                     "return 84/2;","return ~0;","return -3>>1;"],1):
                src.write_text("int main(){"+body+"}")
                for args in [("ir",src),("run",src),*[( "convert",src,"--to",lang) for lang in ("c","rust","python","go")]]:
                    check(run(*args)==run(*args,exe=reference),"legacy",f"IR{i}: {args[0]}")
                legacy=root/"legacy.durir";legacy.write_bytes(run("ir",src))
                typed("ir",legacy,deny=True)
                check(True,"boundary","typed CLI refuses old wire")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path);p.add_argument("--reference",type=Path)
    p.add_argument("--cc",default="cc");p.add_argument("--rustc",default="rustc");p.add_argument("--go")
    p.add_argument("--llvm-bin",type=Path);p.add_argument("--baseline-only",action="store_true");p.add_argument("--mutable-root-supported",action="store_true")
    a=p.parse_args()
    if not a.baseline_only and not a.reference:p.error("--reference required")
    counts=qualify(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None,
                   a.cc,a.rustc,a.go,a.llvm_bin.resolve(strict=True) if a.llvm_bin else None,a.baseline_only,a.mutable_root_supported)
    print(json.dumps({"result":"passed","checks":counts,"total":sum(counts.values()),"scope":"typed IR8 finite scalar behavior; no whole machine proof"},sort_keys=True))
