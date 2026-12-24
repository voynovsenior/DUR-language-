#!/usr/bin/env python3
"""Independent CLI checks for the metered Genesis executor and resource envelope."""
import argparse
import collections
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("genesis",type=Path)
    parser.add_argument("--reference",type=Path,required=True)
    opt=parser.parse_args()
    cli,old=[str(p.resolve(strict=True)) for p in (opt.genesis,opt.reference)]
    n=collections.Counter()
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        src=wd/"test.dur"; ir=wd/"test.durir"
        def run(argv,reject=False):
            p=subprocess.run(argv,cwd=wd,capture_output=True,timeout=30)
            if (p.returncode!=0)!=reject:
                raise RuntimeError(f"{argv}: exit {p.returncode}: {p.stderr!r} {p.stdout[:200]!r}")
            return p
        def vm(path,*args):
            return json.loads(run([cli,"run",path,*args]).stdout)
        def plan(path,*args):
            return json.loads(run([cli,"shield",path,*args]).stdout)
        def check(ok,category,detail):
            if not ok: raise ValueError(f"{category}: {detail}")
            n[category]+=1
        def source(s):
            src.write_text(s)
            raw=run([cli,"ir",src]).stdout
            check(run([old,"ir",src]).stdout==raw,"legacy","unchanged canonical IR")
            ir.write_bytes(raw)
        def result(r,value,fuel):
            return r["outcome"]=="returned" and r["value"]==str(value) and r["fuel_used"]==fuel
        def trap(r,kind,fn,pc,fuel):
            t=r["trap"]
            return r["outcome"]=="trapped" and t["kind"]==kind and t["function"]==fn and t["pc"]==pc and r["fuel_used"]==fuel
        source("int main(){return 6*7;}")
        check(result(vm(src),42,3),"vm","implicit return free")
        check(result(vm(ir,"--fuel","3","--trace","6"),42,3),"vm","exact fuel")
        zero=vm(ir,"--fuel","0","--trace","10")
        check(trap(zero,"fuel_exhausted","main",0,0),"vm","zero fuel")
        check(len(zero["trace"])==1 and zero["trace"][0]["phase"]=="before","trace","failed before only")
        source("int f(int a,int b){int x=a-b;if(x>0){return x;}else{return 0-x;}} int main(){return f(8,3);}")
        command=["--fuel","17","--trace","100"]
        full=vm(src,*command)
        check(result(full,5,13),"vm","charged call, taken true arm, explicit ret")
        check(vm(ir,*command)==full,"trace","source/IR deterministic")
        check(run([cli,"run",src,*command]).stdout==run([cli,"run",src,*command]).stdout,"trace","byte identical")
        check(not full["trace_truncated"] and len(full["trace"])==26,"trace","two snapshots per op")
        t=full["trace"]
        # The call's Before contains the evaluated arguments. The child's
        # first step follows, then the call's After only after the return.
        check(t[4]["phase"]=="before" and t[4]["function"]=="main" and t[4]["pc"]==2
              and t[4]["stack"]==[{"int":"8"},{"int":"3"}],"trace","ordered arguments")
        check(t[5]["function"]=="f" and t[5]["depth"]==2 and t[5]["pc"]==0 and t[5]["fuel_used"]==3,
              "trace","callee entry")
        check(t[-1]["function"]=="main" and t[-1]["phase"]=="after" and t[-1]["stack"]==[{"int":"5"}],
              "trace","caller return")
        check(any(e["stack"]==[{"bool":True}] for e in t) and any(e["locals"]==["5"] for e in t),
              "trace","typed Boolean and initialized local")
        cut=vm(ir,"--trace","5")
        check(result(cut,5,13) and cut["trace_truncated"] and cut["trace"]==t[:5],"trace","bounded prefix")
        none=vm(ir)
        check(result(none,5,13) and none["trace"]==[] and not none["trace_truncated"],"trace","disabled")
        child=vm(src,"--function","f","--arg","1","--arg","5","--fuel","12")
        check(result(child,4,12),"vm","false branch and explicit ret")
        report=plan(ir)
        check(report["max_fuel"]==17 and report["max_call_depth"]==2 and report["max_frame_stack"]==2
              and report["max_frame_locals"]==1,"shield","conservative envelope")
        check(report["effects"]==[] and report["capabilities"]==[],"shield","no IR effects")
        check(plan(src,"--budget","17")==dict(report,budget=17),"shield","exact static bound")
        check(plan(ir,"--function","f")["max_fuel"]==14,"shield","function-specific envelope")
        check(not run([cli,"shield",ir,"--budget","16"],reject=True).stdout,"refusal","static budget")
        # A first failure at f's explicit ret is propagated without caller after.
        exhausted=vm(ir,"--fuel","12","--trace","100")
        check(trap(exhausted,"fuel_exhausted","f",9,12),"vm","callee ret fuel")
        check(exhausted["trace"][-1]["function"]=="f" and exhausted["trace"][-1]["phase"]=="before"
              and exhausted["trace"][-1]["pc"]==9,"trace","no outer after trap")
        # Actual report consumed by the snapshot reader without mutation.
        timeline=Path(__file__).resolve().parents[1]/"time_machine.py"
        tracefile=wd/"trace.json"; tracefile.write_text(json.dumps(full))
        for mode,at,want in (("show",4,4),("step",4,5),("back",5,4)):
            shown=run([sys.executable,timeline,mode,tracefile,"--at",str(at)]).stdout
            check(f"event {want} |".encode() in shown,"timeline",mode)
        check(b"event 5 |" in run([sys.executable,timeline,"find",tracefile,"--function","f","--pc","0","--phase","before"]).stdout,
              "timeline","find")
        tracefile.write_text(json.dumps(cut))
        check(not run([sys.executable,timeline,"step",tracefile,"--at","4"],reject=True).stdout,"timeline","no invented snapshot")
        source("int main(){return f(9223372036854775807);} int f(int x){return (x+1)-1;}")
        overflow=vm(ir,"--trace","20")
        check(trap(overflow,"overflow","f",2,5),"vm","first checked overflow")
        check(overflow["trace"][-1]["pc"]==2 and overflow["trace"][-1]["phase"]=="before","trace","overflow has no after")
        source("int main(){if(1==1){return 9;}else{return 9223372036854775807+1;}}")
        r=vm(ir,"--fuel","6")
        check(result(r,9,6),"vm","unused overflow not executed")
        for extra in [["--function","outside"],["--arg","1"],["--fuel","1000001"],["--trace","4097"],
                      ["--fuel","-1"],["--arg","9223372036854775808"],["--unknown","1"]]:
            check(not run([cli,"run",ir,*extra],reject=True).stdout,"refusal",str(extra))
        # Trace value-cell resource bound is independent of requested event limit.
        body="".join(f"const {i}\nbind {i}\n" for i in range(400))+"local 399\n"
        ir.write_text("DURIR 2 i64-checked\nfn main 0 1\n"+body+"end\n")
        capped=vm(ir,"--trace","4096")
        cells=sum(len(e["stack"])+len(e["locals"]) for e in capped["trace"])
        check(result(capped,399,801) and capped["trace_truncated"] and len(capped["trace"])<1602
              and cells<=65536,"trace","snapshot cell cap")
        for bad in [b"invalid", b"DURIR 2 i64-checked\nfn main 0 1\nlocal 0\nend\n"]:
            ir.write_bytes(bad)
            for verb in ("run","shield"):
                check(not run([cli,verb,ir],reject=True).stdout,"refusal","invalid IR")
    print(json.dumps({"result":"passed","checks":dict(n),"total":sum(n.values()),
                      "not_covered":["OS isolation","native execution","consensus tariff","reverse execution"]},sort_keys=True))


if __name__=="__main__":
    main()
