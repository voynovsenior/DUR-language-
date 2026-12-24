#!/usr/bin/env python3
"""Independent recovery/import/Python CLI checks for the bounded Genesis profile."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def semantic_wire(wire):
    # Only source byte spans are excluded; function/parameter order, version,
    # opcodes and operands must remain byte-for-byte identical.
    return b"\n".join(b" ".join(line.split(b" ")[:2]+line.split(b" ")[4:])
                      if line.startswith(b"fn ") else line
                      for line in wire.split(b"\n"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis",type=Path)
    for i in range(1,4):
        parser.add_argument(f"--ir{i}-reference",type=Path,required=True)
    opt=parser.parse_args()
    cli=str(opt.genesis.resolve(strict=True))
    refs=[str(getattr(opt,f"ir{i}_reference").resolve(strict=True)) for i in range(1,4)]
    counts=collections.Counter()
    cases=[
        (1,"simple","// комментарий\nint main(){return -(8-3)*7;}",-35),
        (1,"minimum","int main(){return -9223372036854775808;}",-9223372036854775808),
        (1,"maximum","int main(){return 9223372036854775807;}",9223372036854775807),
        (1,"overflow","int main(){return (9223372036854775807+1)-1;}",None),
        (2,"call_order","int main(){return z(8,3);} int z(int a,int b){return a-b;}",5),
        (2,"bind","int f(int loc0){int x=loc0+1;int y=x*x;return y-x;} int main(){return f(4);}",20),
        (2,"unused_trap","int main(){int x=9223372036854775807+1;return 3;}",None),
        (2,"callee_trap","int main(){return f(-9223372036854775808);} int f(int x){return -x;}",None),
        (3,"lazy_else","int f(int x){if(x==0){return 42;}else{return 9223372036854775807+1;}} int main(){return f(0);}",42),
        (3,"lazy_then","int main(){if(-1>0){return -(-9223372036854775808);}else{return 3;}}",3),
        (3,"taken_trap","int main(){if(-1<0){return -(-9223372036854775808);}else{return 3;}}",None),
        (3,"cmp_trap","int main(){if(9223372036854775807*2>0){return 1;}else{return 2;}}",None),
    ]
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        src=wd/"original.dur"; ir=wd/"original.durir"; recovered=wd/"recovered.dur"
        def run(argv,reject=False):
            p=subprocess.run(argv,cwd=wd,capture_output=True,timeout=30)
            if (p.returncode!=0)!=reject:
                raise RuntimeError(f"{argv}: exit {p.returncode}: {p.stderr!r}")
            return p
        def check(ok,category,detail):
            if not ok: raise ValueError(f"{category}: {detail}")
            counts[category]+=1
        caps=json.loads(run([cli,"capabilities"]).stdout)
        check("python" in caps["export"] and caps["metadata_recovery"] is True and caps["canonical_c_rust_import"] is True and caps["universal_import"] is False
              and caps["native_m5_verified"] is False,"capabilities","restricted claims")
        for version,name,s,want in cases:
            src.write_text(s)
            raw=run([cli,"ir",src]).stdout
            check(raw.startswith(f"DURIR {version} ".encode()) and
                  run([refs[version-1],"ir",src]).stdout==raw,"legacy",name)
            ir.write_bytes(raw)
            output=run([cli,"recover",ir]).stdout
            check(bool(output) and run([cli,"recover",ir]).stdout==output,"recover",name+" deterministic")
            recovered.write_bytes(output)
            check(semantic_wire(run([cli,"ir",recovered]).stdout)==semantic_wire(raw),"recover",name+" relower")
            check(b"OK DURIR" in run([cli,"check",recovered]).stdout,"recover",name+" frontend")
            for lang,suffix in (("c","c"),("rust","rs")):
                foreign=wd/f"original.{suffix}"
                target=run([cli,"convert",ir,"--to",lang]).stdout
                foreign.write_bytes(target)
                command=[cli,"import",foreign,"--from",lang,"--ir",ir]
                got=run(command).stdout
                check(got==output,"import",name+" "+lang)
                # Same behavior, but no claim of general edited imports.
                foreign.write_bytes(target+b"\n")
                check(not run(command,reject=True).stdout,"refusal",name+" changed target")
                foreign.write_bytes(target)
                altered=wd/"altered.dur"
                altered.write_text("int main(){return 424242;}")
                other=wd/"other.durir"
                other.write_bytes(run([cli,"ir",altered]).stdout)
                check(not run([cli,"import",foreign,"--from",lang,"--ir",other],reject=True).stdout,
                      "refusal",name+" wrong sidecar")
            py=wd/"exported.py"
            py.write_bytes(run([cli,"convert",ir,"--to","python"]).stdout)
            for path in (ir,src,recovered):
                # Generated comments/spans can differ after recovery; outcomes cannot.
                py.write_bytes(run([cli,"convert",path,"--to","python"]).stdout)
                got=run([sys.executable,py],reject=want is None)
                check((not got.stdout and b"overflow" in got.stderr.lower()) if want is None else got.stdout==f"{want}\n".encode(),
                      "python",name+path.name)
        prev=wd/"existing.dur"; prev.write_bytes(b"keep")
        check(not run([cli,"recover",ir,"--out",prev],reject=True).stdout and prev.read_bytes()==b"keep",
              "refusal","recover no-clobber")
        foreign=wd/"original.c"; foreign.write_bytes(run([cli,"convert",ir,"--to","c"]).stdout)
        check(not run([cli,"import",foreign,"--from","c","--ir",ir,"--out",prev],reject=True).stdout
              and prev.read_bytes()==b"keep","refusal","import no-clobber")
        foreign.write_text("int main(void){return 0;}\n")
        check(not run([cli,"import",foreign,"--from","c","--ir",ir],reject=True).stdout,
              "refusal","arbitrary C")
        target=wd/"no.dur"
        for bad in [b"garbage",b"DURIR 1 i64-checked\nfn main 0 1\nconst 0\nadd\nend\n",
                    b"DURIR 3 i64-checked\nfn main 0 1\nconst 0\nret\nend\n",
                    b"DURIR 1 i64-checked\nfn main 0 1\nconst -1\nend\n"]:
            ir.write_bytes(bad)
            check(not run([cli,"recover",ir,"--out",target],reject=True).stdout and not target.exists(),
                  "refusal","invalid/non-representable recover input")
        print(json.dumps({"result":"passed","checks":dict(counts),"total":sum(counts.values()),
                          "not_covered":["arbitrary foreign import","machine decompilation","native macOS","whole-program proof"]},sort_keys=True))


if __name__=="__main__":
    main()
