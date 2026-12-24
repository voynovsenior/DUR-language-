#!/usr/bin/env python3
"""Compare bounded mixed-scalar branchless leaves with total eager immutable bindings."""
import argparse
import json
from pathlib import Path
import sys
import verify_typed_total_local_tree_smt as loc
tree=loc.tree
require=tree.require
PROFILE="dur3-l4-ir8-scalar-total-local-linear-qfbv-z3-v1"
SCOPE=("Selected branchless IR8 i64/Bool functions, bounded total root bindings; return value or first "
       "arithmetic trap only. Transparent constant guard plus bounded substitution plus pinned solver. "
       "Not a certificate; no source, native, trace, fuel, or whole-program claim.")


def linear(ir,fn):
    normalized,n=loc.expand(ir,fn)
    types,result,ops=tree.parse(normalized,fn)
    require(not any(row[0]=="brfalse" for row in ops),"linear profile excludes branches")
    return types,result,n


def guarded(ir,fn,result):
    # The validated original has no branches. Keep eager bindings at root;
    # every tail instruction is reached exactly as before by a constant-true condition.
    rows=ir[:-1].decode("ascii").split("\n")
    h=next(i for i,row in enumerate(rows) if row.startswith("fn "+fn+" "))
    e=rows.index("end",h+1);ops=rows[h+1:e]
    prefix=max((i+1 for i,row in enumerate(ops) if row.startswith("bind ")),default=0)
    require(len(ops)+4<=tree.pin.MAX_OPS,"constant guard instruction bound")
    dead="const 0" if result=="i64" else "bool false"
    guarded=ops[:prefix]+["bool true","brfalse "+str(len(ops)+2)]+ops[prefix:]+[dead,"ret"]
    return ("\n".join(rows[:h+1]+guarded+rows[e:])+"\n").encode("ascii")


def compare(before,after,function="main",*,library=tree.pin.DEFAULT_Z3,dur=None,timeout=2000):
    out={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN"}
    try:
        types,result,n=linear(before,function)
        at,ar,m=linear(after,function)
        require((types,result)==(at,ar) and n+m>0,"signature mismatch or no bindings")
        first=guarded(before,function,result)
        inner=loc.compare(first,after,function,library=library,dur=dur,timeout=timeout)
        out.update(before_ir_sha256=tree.pin.digest(before),after_ir_sha256=tree.pin.digest(after),
                   guarded_before_sha256=tree.pin.digest(first),bindings=[n,m],function=function)
        for k in ("z3_sha256","z3_version","query_sha256"):
            if k in inner: out[k]=inner[k]
        if inner["status"]=="SOLVER_UNSAT_EQUIVALENT":
            out.update(status=inner["status"],kind="trusted-constant-guard-and-total-binding-elimination-plus-solver-relative-unsat-no-certificate")
        elif inner["status"]=="CHECKED_COUNTEREXAMPLE":
            blob=tree.sentinel.read_bounded(Path(dur),tree.verify_source.COMPILER_LIMIT,"trusted VM")
            require(tree.pin.digest(blob)==inner["vm_sha256"],"VM changed between guard replay and original replay")
            args=[v if t=="bool" else int(v) for t,v in zip(types,inner["args"])]
            for ir,outcome in ((before,inner["before"]),(after,inner["after"])):
                require(list(tree.vm_outcome(blob,ir,function,args,result))==outcome,"original VM disagrees with guard")
            for k in ("status","args","before","after","vm_sha256"): out[k]=inner[k]
        else:
            out["reason"]=inner.get("reason","inner profile refused")
    except (tree.sentinel.Unknown,KeyError,TypeError,ValueError,OSError,UnicodeError,tree.pin.subprocess.SubprocessError) as err:
        out["reason"]=str(err)[:256]
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("before",type=Path);p.add_argument("after",type=Path)
    p.add_argument("--function",default="main");p.add_argument("--dur",type=Path)
    p.add_argument("--z3-library",type=Path,default=tree.pin.DEFAULT_Z3);p.add_argument("--timeout-ms",type=int,default=2000)
    a=p.parse_args()
    try:
        report=compare(tree.sentinel.read_bounded(a.before,tree.sentinel.MAX_IR,"before"),
            tree.sentinel.read_bounded(a.after,tree.sentinel.MAX_IR,"after"),a.function,dur=a.dur,library=a.z3_library,timeout=a.timeout_ms)
    except (tree.sentinel.Unknown,OSError) as exc: report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","reason":str(exc)[:256]}
    print(json.dumps(report,sort_keys=True));sys.exit({"SOLVER_UNSAT_EQUIVALENT":0,"CHECKED_COUNTEREXAMPLE":3}.get(report["status"],2))
