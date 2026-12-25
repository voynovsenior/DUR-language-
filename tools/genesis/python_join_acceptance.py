#!/usr/bin/env python3
"""Verify Python conditional Morph through actual CLI and native source/reexports."""
import argparse
import hashlib
import itertools
import json
import os
import pathlib
import random
import sys
import subprocess
import tempfile
import trinity_ir8 as tr
from qa.acceptance32 import Case

def call(*args, ok=True,env=None):
    p=subprocess.run(args,capture_output=True,text=True,timeout=120,env=env)
    if (p.returncode==0)!=ok:
        raise AssertionError((args,p.returncode,p.stdout,p.stderr))
    return p.stdout

def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ["candidate","baseline","rustc","go"]:
        parser.add_argument("--"+key,type=pathlib.Path,required=True)
    parser.add_argument("--cc",default="cc")
    p=parser.parse_args()
    base,candidate,go=(x.resolve() for x in (p.baseline,p.candidate,p.go))
    compiler=p.rustc.absolute()
    root=pathlib.Path(__file__).resolve().parents[2]
    fixture=(root/"tests/genesis_typed_import_python_joins.rs").read_text()
    original=fixture.split('const SOURCE: &str = r#"',1)[1].split('"#;',1)[0]
    rng=random.Random(7431)
    seeds=[-(1<<63),(1<<63)-1,-42,-1,0,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(25)]
    inputs=list(itertools.product([False,True],[False,True],[False,True],seeds))
    representative=list(itertools.product([False,True],[False,True],[False,True],seeds[:3]))
    def oracle(row,mask):
        a,b,c,seed=row
        y=(seed^mask) if a else (seed&-9)
        y^=82 if b else 86
        y=(y|8) if c else (y&7)
        return y^42 if b else y
    def arg(x): return str(x).lower()
    summary={"candidate_sha256":h(candidate),"baseline_sha256":h(base),"positive_vectors":len(inputs),"mutant_vectors":len(inputs),"legacy_exact_source_and_wire":0,"new_negative_cases":0,"runtime_observations":0,"native_original_observations":0,"native_reexport_observations":0,"reexport_vectors_per_profile":len(representative),"structural_recovery_cases":0}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        env=os.environ.copy()
        env.update(GOTOOLCHAIN="local",GO111MODULE="off",GOPROXY="off",GOSUMDB="off")
        env.setdefault("GOCACHE",str(d/"gocache"))
        all_outputs=[]
        for mask,label in [(13,"original"),(14,"mutant")]:
            wd=d/label;wd.mkdir()
            src=original.replace("y ^= 13",f"y ^= {mask}")
            assert src!=original if mask!=13 else src==original
            pyfile=wd/"original.py";pyfile.write_text(src)
            dur=wd/"source.dur";ir=wd/"source.durir";rec=wd/"recovered.dur";recir=wd/"recovered.durir"
            call(candidate,"typed","import-source",pyfile,"--from","python","--out",dur)
            call(candidate,"typed","ir",dur,"--out",ir)
            call(candidate,"typed","recover",ir,"--out",rec)
            call(candidate,"typed","ir",rec,"--out",recir)
            assert tr.structural_ir(ir.read_bytes())==tr.structural_ir(recir.read_bytes())
            summary["structural_recovery_cases"]+=1
            want=[oracle(row,mask) for row in inputs]
            for f in [dur,ir,rec]:
                got=[]
                for row in inputs:
                    args=sum((["--arg",arg(x)] for x in row),[])
                    result=json.loads(call(candidate,"typed","run",f,"--function","f",*args))
                    assert result["outcome"]=="returned",result
                    got.append(int(result["value"]["int"]))
                assert got==want,(label,f)
                summary["runtime_observations"]+=len(got)
            native=src+"\n"+''.join("v=f("+','.join(map(repr,r))+")\nassert type(v) is int\nprint(v)\n" for r in inputs)
            pyfile.write_text(native)
            got=list(map(int,call(sys.executable,"-I",pyfile).split()))
            assert got==want,label
            summary["native_original_observations"]+=len(got)
            subset=[Case("f",row,oracle(row,mask)) for row in representative]
            for target in ["c","rust","python","go"]:
                actual=tr.native_results(candidate,ir,subset,target,p.cc,str(compiler),str(go))
                assert actual==[r.result for r in subset],(label,target,actual)
                summary["native_reexport_observations"]+=len(actual)
            all_outputs.append(want)
        changed=sum(x!=y for x,y in zip(*all_outputs))
        assert changed>0
        summary["mutant_expected_changes"]=changed
        for f in sorted((root/"examples/genesis/import").glob("typed*.py")):
            if f.name in ("typed_python_joins.py","typed_python_ranges.py","typed_python_range_joins.py"):continue
            old=d/"old.dur";new=d/"new.dur";oldir=d/"old.ir";newir=d/"new.ir"
            call(base,"typed","import-source",f,"--from","python","--out",old)
            call(candidate,"typed","import-source",f,"--from","python","--out",new)
            assert old.read_bytes()==new.read_bytes(),f
            call(base,"typed","ir",old,"--out",oldir)
            call(candidate,"typed","ir",new,"--out",newir)
            assert oldir.read_bytes()==newir.read_bytes(),f
            summary["legacy_exact_source_and_wire"]+=1
            for path in [old,new,oldir,newir]:path.unlink()
        for body in [
            "x: int = 0\n    if a:\n        x = 9223372036854775807\n    else:\n        x = 0\n    x += 1\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = seed\n    x += 1\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    else:\n        x //= 0\n    return x",
            "x: int = -7\n    if a:\n        x = 1\n    else:\n        x //= 3\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = True\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    else:\n        z: int = 2\n        x = z\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    else:\n        x = 2\n        return x\n    return x",
            "x: int = 0\n    if a:\n        x = 1\n    return x",
            "if a:\n        seed = 1\n    else:\n        seed = 2\n    return seed",
        ]:
            pyfile=d/"negative.py";dur=d/"negative.dur"
            pyfile.write_text("def f(a: bool, seed: int) -> int:\n    "+body+"\ndef main() -> int:\n    return f(True, 0)\n")
            call(candidate,"typed","import-source",pyfile,"--from","python","--out",dur,ok=False)
            assert not dur.exists()
            summary["new_negative_cases"]+=1
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
