#!/usr/bin/env python3
"""Actual CLI / native C11 bounded initialized scalar-write qualification."""
import argparse
import hashlib
import itertools
import json
import pathlib
import random
import subprocess
import tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case

def call(*args,ok=True):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120)
    if (p.returncode==0)!=ok:
        raise AssertionError((args,p.returncode,p.stdout,p.stderr))
    return p.stdout

def h(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def c_arg(value): return tr.arg_literal(value,"c")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ["candidate","baseline","rustc","go"]:
        parser.add_argument("--"+key,type=pathlib.Path,required=True)
    parser.add_argument("--cc",default="cc")
    p=parser.parse_args()
    base,candidate,go=(x.resolve() for x in (p.baseline,p.candidate,p.go))
    compiler=p.rustc.absolute()
    root=pathlib.Path(__file__).resolve().parents[2]
    fixture=(root/"tests/genesis_typed_import_c_mutation.rs").read_text()
    original=fixture.split('const SOURCE: &str = r#"',1)[1].split('"#;',1)[0]
    rng=random.Random(7412)
    seeds=[-(1<<63),(1<<63)-1,-42,-1,0,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(121)]
    inputs=list(itertools.product(seeds,[False,True]))
    representative=list(itertools.product(seeds[:8],[False,True]))
    static_pairs=[(-8,-4),(-8,4),(0,0),(0,1),(1,-1),(7,3),(-(1<<63),1),(1,(1<<63)-1),((1<<63)-1,1)]
    def oracle(row,mask):
        seed,b=row
        y=((seed^mask)&-9)|8
        return y if b else y^22
    def static_oracle(x,y,op):
        if op=="+":v=x+y
        elif op=="-":v=x-y
        elif op=="*":v=x*y
        elif op in ("/","%"):
            if y==0 or (x==-(1<<63) and y==-1):return None
            q=abs(x)//abs(y)
            if (x<0)!=(y<0):q=-q
            v=q if op=="/" else x-q*y
        elif op in ("<<",">>"):
            if x<0 or not 0<=y<64:return None
            v=x<<y if op=="<<" else x>>y
        elif op=="&":v=x&y
        elif op=="|":v=x|y
        elif op=="^":v=x^y
        else:raise AssertionError(op)
        return v if -(1<<63)<=v<(1<<63) else None
    good=[];bad=[]
    for op,(x,y) in itertools.product(["+","-","*","/","%","<<",">>","&","|","^"],static_pairs):
        result=static_oracle(x,y,op)
        if result is None:bad.append((x,y,op))
        else:good.append((x,y,op,result))
    summary={"candidate_sha256":h(candidate),"baseline_sha256":h(base),"positive_vectors":len(inputs)+len(good),"mutant_vectors":len(inputs),"legacy_exact_source_and_wire":0,"new_negative_cases":0,"static_arithmetic_refusals":0,"runtime_observations":0,"native_original_observations":0,"native_reexport_observations":0,"structural_recovery_cases":0}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        def verify(wd,src,rows,subset):
            wd.mkdir();f=wd/"original.c";f.write_text(src)
            dur=wd/"source.dur";ir=wd/"source.durir";rec=wd/"recovered.dur";recir=wd/"recovered.durir"
            call(candidate,"typed","import-source",f,"--from","c","--out",dur)
            call(candidate,"typed","ir",dur,"--out",ir)
            call(candidate,"typed","recover",ir,"--out",rec)
            call(candidate,"typed","ir",rec,"--out",recir)
            assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(recir.read_bytes())
            summary["structural_recovery_cases"]+=1
            want=[r.result for r in rows]
            for f2 in [dur,ir,rec]:
                got=[]
                for row in rows:
                    args=sum((["--arg",str(x).lower()] for x in row.args),[])
                    result=json.loads(call(candidate,"typed","run",f2,"--function",row.name,*args))
                    assert result["outcome"]=="returned",result
                    got.append(int(result["value"]["int"]))
                assert got==want,f2
                summary["runtime_observations"]+=len(got)
            driver=src.replace("int64_t main(void)","int64_t dur_fragment_main(void)")+"\n#include <stdio.h>\n#include <inttypes.h>\nint main(void){\n"
            for row in rows:
                driver+='printf("%" PRId64 "\\n",'+row.name+'('+','.join(c_arg(x) for x in row.args)+'));\n'
            driver+="return 0;}\n"
            f.write_text(driver)
            for mode in ["-O0","-O2"]:
                exe=wd/"native"
                call(p.cc,"-std=c11","-pedantic-errors","-Wall","-Wextra","-Werror",mode,"-fsanitize=undefined","-fno-sanitize-recover=all",f,"-o",exe)
                got=list(map(int,call(exe).split()))
                assert got==want,(wd,mode)
                summary["native_original_observations"]+=len(got)
            for target in ["c","rust","python","go"]:
                actual=tr.native_results(candidate,ir,subset,target,p.cc,str(compiler),str(go))
                assert actual==[r.result for r in subset],(wd,target,actual)
                summary["native_reexport_observations"]+=len(actual)
            return want
        outputs=[]
        for mask,label in [(13,"original"),(14,"mutant")]:
            src=original.replace("y^=INT64_C(13)",f"y^=INT64_C({mask})")
            assert (src!=original)==(mask!=13)
            outputs.append(verify(d/label,src,[Case("f",row,oracle(row,mask)) for row in inputs],[Case("f",row,oracle(row,mask)) for row in representative]))
        changed=sum(x!=y for x,y in zip(*outputs));assert changed>0
        summary["mutant_expected_changes"]=changed
        static_src="#include <stdint.h>\n";static_rows=[];static_reps=[];seen=set()
        for i,(x,y,op,result) in enumerate(good):
            name=f"g{i}"
            static_src+=f"int64_t {name}(void){{int64_t x={c_arg(x)};const int64_t y={c_arg(y)};x {op}= y;return x;}}\n"
            row=Case(name,(),result);static_rows.append(row)
            if op not in seen:seen.add(op);static_reps.append(row)
        static_src+="int64_t main(void){return INT64_C(0);}\n"
        verify(d/"static",static_src,static_rows,static_reps)
        for f in sorted((root/"examples/genesis/import").glob("typed*.c")):
            if f.name in ("typed_c_mutation.c","typed_c_joins.c","typed_c_ranges.c","typed_c_range_joins.c"):continue
            old=d/"old.dur";new=d/"new.dur";oldir=d/"old.ir";newir=d/"new.ir"
            call(base,"typed","import-source",f,"--from","c","--out",old)
            call(candidate,"typed","import-source",f,"--from","c","--out",new)
            assert old.read_bytes()==new.read_bytes(),f
            call(base,"typed","ir",old,"--out",oldir)
            call(candidate,"typed","ir",new,"--out",newir)
            assert oldir.read_bytes()==newir.read_bytes(),f
            summary["legacy_exact_source_and_wire"]+=1
            for path in [old,new,oldir,newir]:path.unlink()
        negative=d/"negative.c";dur=d/"negative.dur"
        def reject(body):
            negative.write_text("#include <stdint.h>\n#include <stdbool.h>\nint64_t f(int64_t seed){"+body+"}int64_t main(void){return f(INT64_C(0));}\n")
            call(candidate,"typed","import-source",negative,"--from","c","--out",dur,ok=False)
            assert not dur.exists()
        for x,y,op in bad:
            reject(f"int64_t x={c_arg(x)};const int64_t y={c_arg(y)};x {op}= y;return x;")
            summary["static_arithmetic_refusals"]+=1
        for body in [
            "int64_t x=INT64_C(1);x=seed;x+=INT64_C(1);return x;",
            "int64_t x=INT64_C(1);x^=seed;x*=INT64_C(0);return x;",
            "int64_t x=INT64_C(1);x=true;return x;",
            "bool x=true;x&=false;return INT64_C(0);",
            "int64_t x=INT64_C(42);x+=1;return x;",
            "int64_t x=INT64_C(42);return x;",
            "const int64_t x=INT64_C(42);x=INT64_C(0);return x;",
            "seed=INT64_C(1);return seed;",
            "int64_t x; x=INT64_C(1);return x;",
            "int64_t x=INT64_C(1);x=(x=INT64_C(0));return x;",
        ]:
            reject(body);summary["new_negative_cases"]+=1
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
