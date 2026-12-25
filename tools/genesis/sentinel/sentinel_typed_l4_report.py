#!/usr/bin/env python3
"""Add optional bounded, solver-relative L4 equivalence to the scoped Sentinel report."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import subprocess
import sys
import sentinel_typed_report as base
import verify_typed_scalar_tree_smt as tree
import verify_typed_total_local_tree_smt as local
import verify_typed_total_local_linear_smt as linear

PROFILE="dur3-sentinel-typed-l4-report-v1"
SCOPED=("Selected pure bounded IR8 function equivalence under pinned QF_BV solver, "
        "same canonical value or first arithmetic trap category. Not source, native, "
        "fuel, trace, full-program proof or certificate.")
require=base.sentinel.require
PROFILES={"terminal-tree":tree,"total-local-tree":local,"total-local-linear":linear}

def read_input(path):
    p=Path(path);s=p.suffix
    require(s in (".dur",".durir"),"unsupported input extension")
    return s,base.sentinel.read_bounded(p,base.sentinel.MAX_SOURCE if s==".dur" else base.sentinel.MAX_IR,"input")


def snapshot_ir(suffix,raw,compiler):
    return base.verify_source.lower_snapshot(compiler,raw,typed=True) if suffix==".dur" else raw


def canonical_query(profile,a,b,fn,timeout):
    # Reconstruct the exact input transformation and query digest using the
    # already independent admitted encoder; no solver result is used here.
    if profile=="terminal-tree":
        return tree.query(a,b,fn,timeout)[0]
    if profile=="total-local-linear":
        ta,ra,na=linear.linear(a,fn);tb,rb,nb=linear.linear(b,fn)
        require((ta,ra)==(tb,rb) and na+nb>0,"signature mismatch or no bindings")
        a=linear.guarded(a,fn,ra)
    a,na=local.expand(a,fn);b,nb=local.expand(b,fn)
    require(na+nb>0,"at least one root binding required")
    return tree.query(a,b,fn,timeout)[0]


def validate_proof(r,profile,ir_a,ir_b,fn,query_sha,compiler_sha):
    require(isinstance(r,dict),"invalid L4 receipt")
    require(r.get("profile")==PROFILES[profile].PROFILE and r.get("function")==fn
            and r.get("before_ir_sha256")==tree.pin.digest(ir_a)
            and r.get("after_ir_sha256")==tree.pin.digest(ir_b)
            and r.get("query_sha256")==query_sha
            and r.get("z3_sha256")==tree.pin.Z3_SHA256 and r.get("z3_version")==tree.pin.Z3_VERSION,
            "L4 receipt identity mismatch")
    if r.get("status")=="CHECKED_COUNTEREXAMPLE":
        require(r.get("vm_sha256")==compiler_sha and isinstance(r.get("args"),list)
                and isinstance(r.get("before"),list) and isinstance(r.get("after"),list)
                and r["before"]!=r["after"],"L4 counterexample receipt mismatch")


def replay_counterexample(report,profile,ir_a,ir_b,fn,blob):
    # Independently recheck the original VM observations (not generated
    # transformed IR), under the very same trusted executable bytes.
    normalized=ir_a if profile=="terminal-tree" else local.expand(ir_a,fn)[0]
    types,result,_=tree.parse(normalized,fn)
    require(len(report["args"])==len(types),"counterexample argument arity mismatch")
    args=[]
    for typ,raw in zip(types,report["args"]):
        if typ=="bool":
            require(type(raw) is bool,"counterexample Bool argument mismatch")
            args.append(raw)
        else:
            require(type(raw) is str and raw==str(int(raw)) and tree.pin.MIN<=int(raw)<=tree.pin.MAX,
                    "counterexample i64 argument mismatch")
            args.append(int(raw))
    for key,ir in (("before",ir_a),("after",ir_b)):
        require(list(tree.vm_outcome(blob,ir,fn,args,result))==report[key],"counterexample original VM mismatch")


def inspect_report(before,after,*,compiler=None,compiler_sha256=None,function="main",budget=65536,
                   object_path=None,machine_profile=None,l4_profile=None,z3_library=None,timeout=2000):
    out=base.receipt();out["profile"]=PROFILE
    out["levels"]["L4"]={"status":"UNKNOWN" if l4_profile in PROFILES else "UNSUPPORTED","scope":SCOPED}
    out["levels"]["L4"]["requested_profile"]=l4_profile
    try:
        # Keep one immutable compiler snapshot for both admissions, source
        # replay, solver witness replay and all optional L5 work.
        s_a,raw_a=read_input(before)
        out["input_sha256"]=tree.pin.digest(raw_a)
        require(compiler is not None and isinstance(compiler_sha256,str) and base.HEX.fullmatch(compiler_sha256),
                "explicit trusted compiler path and SHA-256 required")
        p=Path(compiler)
        require(os.access(p,os.X_OK),"trusted compiler unavailable")
        blob=base.sentinel.read_bounded(p,base.verify_source.COMPILER_LIMIT,"trusted compiler")
        out["compiler_sha256"]=tree.pin.digest(blob)
        require(out["compiler_sha256"]==compiler_sha256,"compiler pin mismatch; not executed")
    except (base.sentinel.Unknown,OSError,TypeError,ValueError) as err:
        out["reason"]=str(err)[:256];return out
    with tempfile.TemporaryDirectory(prefix="dur-l4-report-") as directory:
        root=Path(directory);exe=root/"trusted";exe.write_bytes(blob);exe.chmod(0o500)
        f_a=root/("before"+s_a);f_a.write_bytes(raw_a);f_a.chmod(0o400)
        out=base.inspect_report(f_a,compiler=exe,compiler_sha256=compiler_sha256,function=function,budget=budget,
                                object_path=object_path,machine_profile=machine_profile)
        out["profile"]=PROFILE
        l4={"status":"UNKNOWN","scope":SCOPED,"requested_profile":l4_profile};out["levels"]["L4"]=l4
        if l4_profile not in PROFILES:
            l4.update(status="UNSUPPORTED",reason="No known L4 profile selected");return out
        if out["levels"]["L1"]["status"]!="VERIFIED":
            l4["reason"]="Before input was not admitted by pinned compiler";return out
        try:
            s_b,raw_b=read_input(after)
            f_b=root/("after"+s_b);f_b.write_bytes(raw_b);f_b.chmod(0o400)
            r_b=base.inspect_report(f_b,compiler=exe,compiler_sha256=compiler_sha256,function=function,budget=budget)
            out["after_input"]={"input_sha256":tree.pin.digest(raw_b),
                                "input_kind":r_b.get("input_kind"),"admission":r_b["levels"]["L1"]}
            if r_b["levels"]["L1"]["status"]!="VERIFIED":
                l4.update(status="FAILED" if r_b["levels"]["L1"]["status"]=="FAILED" else "UNKNOWN",
                          kind="after-input-admission-rejected",reason="After input was not admitted; no equivalence claim");return out
            ir_a=snapshot_ir(s_a,raw_a,blob);ir_b=snapshot_ir(s_b,raw_b,blob)
            ha,hb=map(tree.pin.digest,(ir_a,ir_b))
            require(ha==out.get("ir_sha256") and hb==r_b.get("ir_sha256"),"canonical IR replay identity mismatch")
            out["after_input"]["ir_sha256"]=hb
            require(type(timeout) is int and 1<=timeout<=tree.pin.MAX_TIMEOUT_MS,"invalid solver timeout")
            try:
                query=canonical_query(l4_profile,ir_a,ir_b,function,timeout)
            except (base.sentinel.Unknown,UnicodeError) as err:
                l4.update(status="UNSUPPORTED",reason="IR outside selected L4 profile: "+str(err)[:160]);return out
            l4["query_sha256"]=tree.pin.digest(query)
            require(z3_library is not None,"explicit pinned Z3 library path required")
            solver=base.sentinel.read_bounded(Path(z3_library),tree.pin.MAX_LIBRARY,"solver")
            l4["actual_z3_sha256"]=tree.pin.digest(solver)
            require(l4["actual_z3_sha256"]==tree.pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            lib=root/"libz3.so.4";lib.write_bytes(solver);lib.chmod(0o400)
            report=PROFILES[l4_profile].compare(ir_a,ir_b,function,library=lib,dur=exe,timeout=timeout)
            if report.get("status")=="UNKNOWN":
                l4.update(reason=report.get("reason","inconclusive solver"),receipt=report);return out
            validate_proof(report,l4_profile,ir_a,ir_b,function,l4["query_sha256"],compiler_sha256)
            if report.get("status")=="SOLVER_UNSAT_EQUIVALENT":
                l4.update(status="VERIFIED",kind="solver-relative-unsat-no-certificate",receipt=report)
            elif report.get("status")=="CHECKED_COUNTEREXAMPLE":
                replay_counterexample(report,l4_profile,ir_a,ir_b,function,blob)
                l4.update(status="FAILED",kind="counterexample-replayed-on-pinned-original-VM",receipt=report)
            else: l4["reason"]="Unexpected L4 status"
        except (base.sentinel.Unknown,OSError,TypeError,ValueError,AttributeError,KeyError,subprocess.SubprocessError) as err:
            l4["reason"]=str(err)[:256]
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("before",type=Path);p.add_argument("after",type=Path)
    p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256");p.add_argument("--function",default="main")
    p.add_argument("--budget",type=int,default=65536);p.add_argument("--object",type=Path);p.add_argument("--machine-profile")
    p.add_argument("--l4-profile");p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000)
    a=p.parse_args()
    r=inspect_report(a.before,a.after,compiler=a.compiler,compiler_sha256=a.compiler_sha256,function=a.function,
                     budget=a.budget,object_path=a.object,machine_profile=a.machine_profile,l4_profile=a.l4_profile,z3_library=a.z3_library,timeout=a.timeout_ms)
    print(json.dumps(r,sort_keys=True));keys=[r["levels"][n]["status"] for n in ("L1","L4")]+[r["shield"]["status"]]
    if a.machine_profile is not None:keys.append(r["levels"]["L5"]["status"])
    return 3 if "FAILED" in keys else 0 if all(x=="VERIFIED" for x in keys) else 2

if __name__=="__main__":sys.exit(main())
