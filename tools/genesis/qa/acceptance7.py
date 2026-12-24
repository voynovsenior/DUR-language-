#!/usr/bin/env python3
"""Black-box IR4 qualification: paths, malformed encodings, timeline and bounds."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = """int pick(int a,int b){
  int k=1;
  if(a<0){
    if(b==0){return 9;}else{return a*9223372036854775807;}
  }else{
    if(a<b){return b+k;}else{return a-b;}
  }
}
int main(){return pick(0,7);}
"""
# Absolute indices, not byte offsets. Deliberately independent of compiler IR.
OPS = """const 1
bind 0
arg 0
const 0
lt
brfalse 16
arg 1
const 0
eq
brfalse 12
const 9
ret
arg 0
const 9223372036854775807
mul
ret
arg 0
arg 1
lt
brfalse 24
arg 1
local 0
add
ret
arg 0
arg 1
sub
ret""".splitlines()


def run_all(binary, reference=None):
    counts = collections.Counter()
    def check(ok, group, detail):
        if not ok:
            raise AssertionError(f"{group}: {detail}")
        counts[group] += 1
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src, ir, out = [tmp / n for n in ("sample.dur", "sample.durir", "new.out")]
        def invoke(*args, reject=False, exe=binary):
            p = subprocess.run([exe, *args], cwd=tmp, capture_output=True, timeout=30)
            if (p.returncode != 0) != reject or (reject and (not p.stderr or p.stdout)):
                raise AssertionError(f"{args}: exit {p.returncode}, stdout={p.stdout[:200]!r}, stderr={p.stderr[:500]!r}")
            return p.stdout
        def js(*args):
            return json.loads(invoke(*args))
        src.write_text(SOURCE)
        canonical = invoke("ir", src)
        lines = canonical.decode().splitlines()
        offset = next(i+1 for i,s in enumerate(lines) if s.startswith("fn pick "))
        check(lines[0] == "DURIR 4 i64-checked" and lines[offset:] == OPS + ["end"], "wire", "absolute pcs / rooted bind")
        ir.write_bytes(canonical)
        check(invoke("ir", ir) == canonical, "wire", "canonical byte roundtrip")
        plan = js("shield", ir)
        pick_plan = js("shield", ir, "--function", "pick")
        check(pick_plan["max_fuel"] == len(OPS) and plan["max_fuel"] == len(OPS)+3 and
              plan["max_call_depth"] == 2 and plan["max_frame_locals"] == 1, "shield", "static sum including untaken arms")
        invoke("shield", src, "--budget", str(plan["max_fuel"]))
        invoke("shield", ir, "--budget", str(plan["max_fuel"]-1), reject=True)
        check(True, "shield", "exact budget vs insufficient budget")
        for a,b,want,pcs in [
            (-2,0,9, list(range(12))),
            (-1,3,-9223372036854775807,list(range(10))+list(range(12,16))),
            (-2,3,"overflow",list(range(10))+list(range(12,15))),
            (1,3,4,list(range(6))+list(range(16,24))),
            (5,2,3,list(range(6))+list(range(16,20))+list(range(24,28))),
            (0,9223372036854775807,"overflow",list(range(6))+list(range(16,23))),
        ]:
            flags = ["--function","pick","--arg",str(a),"--arg",str(b),"--trace","128"]
            r = js("run", ir, *flags)
            check(r == js("run", src, *flags), "trace", "source/encoded same")
            stream = r["trace"]
            check([e["pc"] for e in stream if e["phase"]=="before"] == pcs
                  and not r["trace_truncated"], "trace", "lazy executed pcs only")
            check(r["fuel_used"] == len(pcs) <= pick_plan["max_fuel"], "shield", "exact dynamic fuel below static envelope")
            if want == "overflow":
                check(r["outcome"]=="trapped" and r["trap"]["kind"]=="overflow" and r["trap"]["pc"]==pcs[-1]
                      and stream[-1]["phase"]=="before", "vm", "trapped on selected leaf only")
            else:
                check(r["outcome"]=="returned" and r["value"]==str(want), "vm", "chosen leaf / discarded overflow")
                check(js("run",ir,*flags,"--fuel",str(len(pcs)-1))["trap"]["kind"]=="fuel_exhausted", "vm", "fuel exhaustion before return")
        main = js("run",src,"--trace","128")
        check(main["value"] == "8" and main["fuel_used"] == 17 and
              [e["function"] for e in main["trace"]][-2:] == ["pick","main"],"vm","return into calling frame")
        doc = tmp / "trace.json"
        doc.write_text(json.dumps(main))
        idx = next(i for i,e in enumerate(main["trace"]) if e["function"]=="pick" and e["pc"]==16 and e["phase"]=="before")
        for mode, args in [("show",["--at",str(idx)]),("step",["--at",str(idx-1)]),
                           ("back",["--at",str(idx+1)]),("find",["--function","pick","--pc","16","--phase","before"])]:
            check(f"event {idx} |".encode() in invoke(ROOT/"time_machine.py",mode,doc,*args,exe=sys.executable),
                  "time_machine",mode)
        # Keep mutations valid in isolation whenever possible (in particular, a valid bind index).
        for label, replacements in [
            ("old-header",[(0,"DURIR 3 i64-checked")]),
            ("back-edge",[(offset+9,"brfalse 6")]),
            ("empty-arm",[(offset+9,"brfalse 10")]),
            ("cross-parent",[(offset+9,"brfalse 24")]),
            ("ret-as-else",[(offset+5,"brfalse 15")]),
            ("out-of-range",[(offset+19,"brfalse 28")]),
            ("inside-child",[(offset+5,"brfalse 18")]),
            ("orphan-condition",[(offset+2,"eq")]),
            ("missing-return",[(offset+11,"const 1")]),
            ("nested-bind",[(offset+11,"bind 1")]),
            ("type-mismatch",[(offset+4,"add")]),
        ]:
            mutated = lines.copy()
            for at,s in replacements: mutated[at] = s
            ir.write_text("\n".join(mutated)+"\n")
            for verb in ["ir","run","shield"]:
                fresh = tmp / f"{label}-{verb}.out"
                invoke(verb,ir,"--out",fresh,reject=True)
                check(not fresh.exists(), "malformed", f"{label}/{verb}")
        # A legal straight-line bind in a branch must still fail shape verification;
        # all enclosing PCs below are explicitly updated so targets remain valid.
        inserted = OPS[:10] + ["const 1","bind 1"] + OPS[10:]
        for pc, dest in [(5,18),(9,14),(21,26)]:
            inserted[pc] = f"brfalse {dest}"
        ir.write_text("\n".join(lines[:offset]+inserted+["end"])+"\n")
        invoke("check",ir,reject=True)
        check(True,"malformed","otherwise typed branch-local binding refused")
        out.write_bytes(b"DO NOT REPLACE")
        ir.write_bytes(canonical)
        invoke("ir",ir,"--out",out,reject=True)
        check(out.read_bytes()==b"DO NOT REPLACE","wire","valid no-clobber")
        for n in (16,17):
            body="return 42;"
            for _ in range(n):
                body="if(1==1){"+body+"}else{return 0;}"
            src.write_text("int main(){"+body+"}")
            if n==16:
                check(js("run",src)["value"]=="42","limits","16 nested decisions admitted")
            else:
                invoke("ir",src,reject=True)
                check(True,"limits","17 nested decisions rejected")
            # Construct the equivalent wire by hand, bypassing the source parser.
            def chain(start, remaining):
                if remaining == 0:
                    return ["const 42","ret"]
                yes = chain(start+4,remaining-1)
                return ["const 1","const 1","eq",f"brfalse {start+4+len(yes)}"]+yes+["const 0","ret"]
            ir.write_text("\n".join(["DURIR 4 i64-checked","fn main 0 1"]+chain(0,n)+["end",""]))
            if n==16:
                check(js("run",ir)["value"]=="42","limits","wire depth 16")
            else:
                invoke("check",ir,reject=True)
                check(True,"limits","wire depth 17")
        for code in ("if(1==1){int x=4;return x;}else{return 1;}",
                     "if(1==1){return 1;}else{if(2==2){return 3;}}",
                     "if(1==1){return 1;}else{return 2;}return 3;"):
            src.write_text("int main(){"+code+"}")
            invoke("ir",src,reject=True)
            check(True,"limits","no arm bind / no missing else / no trailing return")
        # These fixture sidecars include original source spans, not just computed values.
        fixtures=ROOT/"sentinel"/"fixtures"
        for name in ("all-leaves","profile","select"):
            check(invoke("ir",fixtures/(name+".dur")) == (fixtures/(name+".durir")).read_bytes(), "legacy", name)
        for version,code in [(1,"return 6*7;"),(2,"int a=6;return a*7;"),
                             (3,"if(2<3){return 42;}else{return 0;}")]:
            src.write_text("int main(){"+code+"}")
            raw=invoke("ir",src)
            check(raw.startswith(f"DURIR {version} ".encode()),"legacy",f"profile {version}")
            if reference:
                check(raw==invoke("ir",src,exe=reference),"legacy",f"previous binary byte stability {version}")
            ir.write_bytes(raw.replace(f"DURIR {version} ".encode(),b"DURIR 4 ",1))
            invoke("ir",ir,reject=True)
            check(True,"legacy",f"nonminimal v4 rejected {version}")
    return counts

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("genesis",type=Path)
    p.add_argument("--reference",type=Path)
    a=p.parse_args()
    c=run_all(a.genesis.resolve(strict=True),a.reference.resolve(strict=True) if a.reference else None)
    print(json.dumps({"result":"passed","checks":c,"total":sum(c.values()),"scope":"integer IR4, not native certification"}, sort_keys=True))
