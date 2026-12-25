#!/usr/bin/env python3
"""Actual CLI / CPython bounded initialized scalar-write qualification."""
import argparse
import hashlib
import itertools
import json
import pathlib
import random
import subprocess
import sys
import tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case

def call(*args,ok=True):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120)
    if (p.returncode==0)!=ok:
        raise AssertionError((args,p.returncode,p.stdout,p.stderr))
    return p.stdout

def h(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ["candidate","baseline","rustc","go"]:
        parser.add_argument("--"+key,type=pathlib.Path,required=True)
    parser.add_argument("--cc",default="cc")
    p=parser.parse_args()
    base,candidate,go=(x.resolve() for x in (p.baseline,p.candidate,p.go))
    compiler=p.rustc.absolute()
    root=pathlib.Path(__file__).resolve().parents[2]
    fixture=(root/"tests/genesis_typed_import_python_mutation.rs").read_text()
    original=fixture.split('const SOURCE: &str = r#"',1)[1].split('"#;',1)[0]
    rng=random.Random(7141)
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
        elif op in ("//","%"):
            if y==0 or (x==-(1<<63) and y==-1):return None
            if (x<0)!=(y<0) and x%y!=0:return None
            v=x//y if op=="//" else x%y
        elif op in ("<<",">>"):
            if not 0<=y<64:return None
            v=x<<y if op=="<<" else x>>y
        elif op=="&":v=x&y
        elif op=="|":v=x|y
        elif op=="^":v=x^y
        else:raise AssertionError(op)
        return v if -(1<<63)<=v<(1<<63) else None
    good=[];bad=[]
    for op,(x,y) in itertools.product(["+","-","*","//","%","<<",">>","&","|","^"],static_pairs):
        result=static_oracle(x,y,op)
        if result is None:bad.append((x,y,op))
        else:good.append((x,y,op,result))
    summary={"candidate_sha256":h(candidate),"baseline_sha256":h(base),"positive_vectors":len(inputs)+len(good),"mutant_vectors":len(inputs),"legacy_exact_source_and_wire":0,"new_negative_cases":0,"static_arithmetic_refusals":0,"runtime_observations":0,"native_original_observations":0,"native_reexport_observations":0,"structural_recovery_cases":0}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        def verify(wd,src,rows,subset):
            wd.mkdir();f=wd/"original.py";f.write_text(src)
            dur=wd/"source.dur";ir=wd/"source.durir";rec=wd/"recovered.dur";recir=wd/"recovered.durir"
            call(candidate,"typed","import-source",f,"--from","python","--out",dur)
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
            driver=src+"\n"+''.join(f"v={r.name}({','.join(map(repr,r.args))})\nassert type(v) is int\nprint(v)\n" for r in rows)
            f.write_text(driver)
            got=list(map(int,call(sys.executable,"-I",f).split()))
            assert got==want,wd
            summary["native_original_observations"]+=len(got)
            for target in ["c","rust","python","go"]:
                actual=tr.native_results(candidate,ir,subset,target,p.cc,str(compiler),str(go))
                assert actual==[r.result for r in subset],(wd,target,actual)
                summary["native_reexport_observations"]+=len(actual)
            return want
        outputs=[]
        for mask,label in [(13,"original"),(14,"mutant")]:
            src=original.replace("y ^= 13",f"y ^= {mask}")
            assert (src!=original)==(mask!=13)
            outputs.append(verify(d/label,src,[Case("f",row,oracle(row,mask)) for row in inputs],[Case("f",row,oracle(row,mask)) for row in representative]))
        changed=sum(x!=y for x,y in zip(*outputs));assert changed>0
        summary["mutant_expected_changes"]=changed
        static_src="";static_rows=[];static_reps=[];seen=set()
        for i,(x,y,op,result) in enumerate(good):
            name=f"g{i}"
            static_src+=f"def {name}() -> int:\n    x: int = {x}\n    y: int = {y}\n    x {op}= y\n    return x\n"
            row=Case(name,(),result);static_rows.append(row)
            if op not in seen:seen.add(op);static_reps.append(row)
        static_src+="def main() -> int:\n    return 0\n"
        verify(d/"static",static_src,static_rows,static_reps)
        for f in sorted((root/"examples/genesis/import").glob("typed*.py")):
            if f.name in ("typed_python_mutation.py","typed_python_joins.py","typed_python_ranges.py","typed_python_range_joins.py"):continue
            old=d/"old.dur";new=d/"new.dur";oldir=d/"old.ir";newir=d/"new.ir"
            call(base,"typed","import-source",f,"--from","python","--out",old)
            call(candidate,"typed","import-source",f,"--from","python","--out",new)
            assert old.read_bytes()==new.read_bytes(),f
            call(base,"typed","ir",old,"--out",oldir)
            call(candidate,"typed","ir",new,"--out",newir)
            assert oldir.read_bytes()==newir.read_bytes(),f
            summary["legacy_exact_source_and_wire"]+=1
            for path in [old,new,oldir,newir]:path.unlink()
        negative=d/"negative.py";dur=d/"negative.dur"
        def reject(body):
            negative.write_text("def f(seed: int) -> int:\n    "+body+"\ndef main() -> int:\n    return f(0)\n")
            call(candidate,"typed","import-source",negative,"--from","python","--out",dur,ok=False)
            assert not dur.exists()
        for x,y,op in bad:
            reject(f"x: int = {x}\n    y: int = {y}\n    x {op}= y\n    return x")
            summary["static_arithmetic_refusals"]+=1
        for body in [
            "x: int = 0\n    x = seed\n    x += 1\n    return x",
            "x: int = 1\n    x ^= seed\n    x *= 0\n    return x",
            "x: int = 42\n    x = True\n    return x",
            "x: int = 42\n    x **= 2\n    return x",
            "x: int = 42\n    x / = 2\n    return x",
            "x = 42\n    return x",
            "seed += 1\n    return seed",
            "x: tuple[int,bool] = (42, True)\n    x[0] = 2\n    return x[0]",
            "x: int = 0\n    if True:\n        x = 1\n        return x\n    else:\n        return x",
            "x: int = 0\n    x: int = 1\n    return x",
        ]:
            reject(body);summary["new_negative_cases"]+=1
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
