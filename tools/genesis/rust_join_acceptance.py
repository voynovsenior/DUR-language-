#!/usr/bin/env python3
"""Verify bounded Rust joins through actual Genesis CLI; no proof claim."""
import argparse
import hashlib
import itertools
import json
import pathlib
import random
import subprocess
import tempfile

def call(*args, ok=True):
    p = subprocess.run(args,capture_output=True,text=True,timeout=60)
    if (p.returncode == 0) != ok:
        raise AssertionError((args,p.returncode,p.stdout,p.stderr))
    return p.stdout

def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--candidate",type=pathlib.Path,required=True)
    cli.add_argument("--baseline",type=pathlib.Path,required=True)
    cli.add_argument("--rustc",type=pathlib.Path,required=True)
    a=cli.parse_args()
    base,candidate=a.baseline.resolve(),a.candidate.resolve()
    compiler=a.rustc.absolute()
    root=pathlib.Path(__file__).resolve().parents[2]
    fixture=(root/"tests/genesis_typed_import_rust_joins.rs").read_text()
    original=fixture.split('const SOURCE: &str = r#"',1)[1].split('"#;',1)[0]
    rng=random.Random(5419)
    seeds=[-(1<<63),(1<<63)-1,-42,-1,0,1,42]+[rng.randint(-(1<<63),(1<<63)-1) for _ in range(25)]
    inputs=list(itertools.product([False,True],[False,True],[False,True],seeds))
    def oracle(row,mask):
        a,b,c,seed=row
        y=(seed^mask) if a else (seed&-9)
        y^=82 if b else 86
        y=(y|8) if c else (y&7)
        return y^42 if b else y
    def arg(x): return str(x).lower()
    summary={"candidate_sha256":h(candidate),"baseline_sha256":h(base),"positive_vectors":len(inputs),"mutant_vectors":len(inputs),"legacy_exact_source_and_wire":0,"new_negative_cases":0,"runtime_observations":0,"native_observations":0}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        all_outputs=[]
        for mask,label in [(13,"original"),(14,"mutant")]:
            src=original.replace("y^=13i64;",f"y^={mask}i64;")
            rs=d/f"{label}.rs"; rs.write_text(src)
            dur=d/f"{label}.dur"; ir=d/f"{label}.durir"; rec=d/f"recovered-{label}.dur"
            call(candidate,"typed","import-source",rs,"--from","rust","--out",dur)
            call(candidate,"typed","ir",dur,"--out",ir)
            call(candidate,"typed","recover",ir,"--out",rec)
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
            native=src.replace("fn main()->i64", "fn dur_fragment_main()->i64")
            native+='\nfn main(){'+''.join('println!("{}",f('+','.join([arg(x) for x in r[:3]]+[str(r[3])+"i64"])+'));\n' for r in inputs)+'}'
            rs.write_text(native)
            for mode in ["yes","no"]:
                exe=d/"native"
                call(compiler,"--edition=2024","-C",f"overflow-checks={mode}",rs,"-o",exe)
                got=list(map(int,call(exe).split()))
                assert got==want,(label,mode)
                summary["native_observations"]+=len(got)
            all_outputs.append(want)
        changed=sum(x!=y for x,y in zip(*all_outputs))
        assert changed>0
        summary["mutant_expected_changes"]=changed
        for f in sorted((root/"examples/genesis/import").glob("typed*.rs")):
            if f.name in ("typed_rust_joins.rs","typed_rust_ranges.rs"): continue
            old=d/"old.dur"; new=d/"new.dur"; oldir=d/"old.ir"; newir=d/"new.ir"
            call(base,"typed","import-source",f,"--from","rust","--out",old)
            call(candidate,"typed","import-source",f,"--from","rust","--out",new)
            assert old.read_bytes()==new.read_bytes(),f
            call(base,"typed","ir",old,"--out",oldir)
            call(candidate,"typed","ir",new,"--out",newir)
            assert oldir.read_bytes()==newir.read_bytes(),f
            summary["legacy_exact_source_and_wire"]+=1
            for path in [old,new,oldir,newir]: path.unlink()
        for body in [
            "let mut x:i64=0i64;if a{x=9223372036854775807i64;}else{x=0i64;}x+=1i64;x",
            "let mut x:i64=0i64;if a{x=1i64;}else{x=seed;}x+=1i64;x",
            "let mut x:i64=0i64;if a{x=1i64;}else{x/=0i64;}x",
            "let mut x:i64=20i64;if a{x+=2i64;}else{x=true;}x",
            "let mut x:i64=0i64;if a{x=1i64;}else{let z:i64=0i64;x=z;}x",
            "let mut x:i64=0i64;if a{x=1i64;}else{x=2i64;x}x",
        ]:
            rs=d/"negative.rs"; dur=d/"negative.dur"
            rs.write_text("fn f(a:bool,seed:i64)->i64{"+body+"}fn main()->i64{f(true,0i64)}")
            call(candidate,"typed","import-source",rs,"--from","rust","--out",dur,ok=False)
            assert not dur.exists()
            summary["new_negative_cases"]+=1
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
