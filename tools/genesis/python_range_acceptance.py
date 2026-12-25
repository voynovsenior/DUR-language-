#!/usr/bin/env python3
"""Actual CLI / CPython bounded literal-range qualification."""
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
    fixture=(root/"tests/genesis_typed_import_python_ranges.rs").read_text()
    original=fixture.split('const SOURCE: &str = r#"',1)[1].split('"#;',1)[0]
    rng=random.Random(9451)
    seeds=[-(1<<63),(1<<63)-1,-42,-1,0,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(121)]
    inputs=list(itertools.product(seeds,[False,True]))
    representative=list(itertools.product(seeds[:8],[False,True]))
    def oracle(row,mut):
        seed,b=row
        x=seed
        for i in range(-2,3): x=(x|i) if mut else (x^i)
        return x if b else x^50
    static=[Case("empty",(),42),Case("maxedge",(),(1<<63)-2),Case("minedge",(),-(1<<63)+1),Case("full",(),42),Case("main",(),42)]
    summary={"candidate_sha256":h(candidate),"baseline_sha256":h(base),"positive_vectors":len(inputs)+len(static),"mutant_vectors":len(inputs)+len(static),"legacy_exact_source_and_wire":0,"new_negative_cases":0,"runtime_observations":0,"native_original_observations":0,"native_reexport_observations":0,"structural_recovery_cases":0}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        outputs=[]
        for mut in [False,True]:
            wd=d/("mutant" if mut else "original");wd.mkdir()
            src=original.replace("x ^= i","x |= i") if mut else original
            assert (src!=original)==mut
            rows=[Case("f",row,oracle(row,mut)) for row in inputs]+static
            subset=[Case("f",row,oracle(row,mut)) for row in representative]+static
            f=wd/"original.py";f.write_text(src)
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
            outputs.append(want)
        changed=sum(x!=y for x,y in zip(*outputs));assert changed>0
        summary["mutant_expected_changes"]=changed
        for f in sorted((root/"examples/genesis/import").glob("typed*.py")):
            if f.name in ("typed_python_ranges.py","typed_python_range_joins.py"):continue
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
        for body in [
            "x: int = 0\n    for i in range(33):\n        x += 1\n    return x",
            "x: int = 0\n    for i in range(seed):\n        x += 1\n    return x",
            "x: int = 0\n    for i in range(3, 0, -1):\n        x += 1\n    return x",
            "x: int = 9223372036854775806\n    for i in range(2):\n        x += 1\n    return x",
            "x: int = 42\n    for i in range(-1, 1):\n        x //= i\n    return x",
            "x: int = -7\n    for i in range(3, 4):\n        x //= i\n    return x",
            "x: int = 0\n    for i in range(2):\n        x += 1\n    return i",
            "x: int = 0\n    for i in range(2):\n        i = 1\n    return x",
            "x: int = 0\n    for i in range(2):\n        x += 1\n    else:\n        x = 0\n    return x",
            "x: int = 0\n    for i in range(2):\n        x += 1\n    range: int = 1\n    return x",
            "x: int = 0\n    for i in range(2):\n        break\n    return x",
        ]:
            reject(body);summary["new_negative_cases"]+=1
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
