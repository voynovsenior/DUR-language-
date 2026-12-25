"""L4 per-function equivalence of complete bounded pure canonical IR8 modules."""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import conditional_scalar_calls as calls
import sentinel
import sentinel_module_contract as contracts
import sentinel_typed_precondition as s
import sentinel_typed_report as base
import verify_typed_scalar_tree_smt as tree
import verify_typed_i64_smt as pin
import verify_source

PROFILE="dur3-sentinel-module-equivalence-report-v1"
MANIFEST="dur3-module-equivalence-manifest-v1"
NULLARY="dur3-nullary-equivalence-v1"
SCOPE=("L4 bounded pure canonical IR8 module inventory equivalence under explicit satisfiable per-function argument domains; "
       "same returned scalar or first arithmetic trap category. All functions covered, each call body expanded separately "
       "without callee assumptions. Same names and signatures required; no proof of source lowering, inputs outside domains, "
       "callsite assumptions, fuel/trace, memory/effects, machine instructions, whole-program properties or certificate.")
require=sentinel.require

def spec_parse(raw,types,result):
    if types:
        cs,_,witness,canonical=s.spec_parse(raw,types,result,"equiv")
        return cs,witness,canonical,s.relations_parse(s.strict_json(canonical),types)
    require(type(raw) is bytes and 0<len(raw)<=s.MAX_SPEC,"nullary equivalence spec size")
    doc=s.strict_json(raw)
    require(type(doc) is dict and set(doc)=={"profile","preconditions"} and doc["profile"]==NULLARY and
            doc["preconditions"]==[],"explicit nullary equivalence domain required")
    canonical=json.dumps(doc,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return [],[],canonical,[]

def inventory(before,after):
    a=calls.parse(before,None,whole=True);b=calls.parse(after,None,whole=True)
    require(list(a)==list(b),"module function inventory mismatch")
    require(all(a[n][:2]==b[n][:2] for n in a),"module function signature mismatch")
    return a,b

def manifest_parse(raw,entries):
    require(type(raw) is bytes and 0<len(raw)<=contracts.MAX_MANIFEST,"manifest size")
    doc=s.strict_json(raw)
    require(type(doc) is dict and set(doc)=={"profile","functions"} and doc["profile"]==MANIFEST,"manifest profile or keys")
    fs=doc["functions"]
    require(type(fs) is dict and set(fs)==set(entries),"manifest must cover exact entire function inventory")
    encoded={n:json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii") for n,v in fs.items()}
    require(all(len(v)<=s.MAX_SPEC for v in encoded.values()),"function domain size")
    return encoded,json.dumps(doc,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")

def query(before,after,fn,raw_spec,mode,timeout):
    require(mode=="module-equiv" and after is not None,"invalid module equivalence worker mode")
    require(type(timeout) is int and 1<=timeout<=contracts.MAX_TIMEOUT,"module timeout limit")
    a,b=inventory(before,after);require(fn in a,"unknown function")
    types,result,left=a[fn];right=b[fn][2]
    cs,witness,canonical,relations=spec_parse(raw_spec,types,result)
    lines=["(set-logic QF_BV)",f"(set-option :timeout {timeout})","(set-option :produce-models true)"]
    lines += [f"(declare-const a{i} {tree.sort(t)})" for i,t in enumerate(types)]
    clauses=[s.expr_constraint(f"a{i}",t,c) for i,(t,c) in enumerate(zip(types,cs))]
    clauses.extend(f"({s.REL_SMT[op]} a{i} a{j})" for i,op,j in relations)
    pre="(and "+" ".join(clauses)+")" if len(clauses)>1 else clauses[0] if clauses else "true"
    lines += [f"(assert {pre})","(check-sat)"]
    l,(lv,le,_)=calls.encode(left,types,result,"ml");r,(rv,re_,_)=calls.encode(right,types,result,"mr")
    lines += l+r+[f"(assert (or (distinct {le} {re_}) (and (= {le} {tree.OK}) (= {re_} {tree.OK}) (distinct {lv} {rv}))))","(check-sat)"]
    smt=("\n".join(lines)+"\n").encode("ascii");require(len(smt)<=pin.MAX_SMT,"SMT size bound")
    return smt,types,result,left,right,cs,witness,canonical,relations

def run_solver(before,after,fn,raw_spec,library,timeout):
    req={"before":base64.b64encode(before).decode(),"after":base64.b64encode(after).decode(),"function":fn,
         "spec":base64.b64encode(raw_spec).decode(),"mode":"module-equiv","library":str(Path(library).resolve()),"timeout":timeout}
    payload=json.dumps(req).encode();require(len(payload)<=pin.MAX_WORKER_INPUT,"worker input bound")
    code,out=pin.bounded_run([sys.executable,str(Path(__file__).resolve()),"--_solver-worker"],2*timeout/1000+3,
                            env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","PYTHONNOUSERSITE":"1"},payload=payload)
    require(code==0,"solver worker refused or timed out")
    return s.strict_json(out)

def inspect_function(before,after,name,raw,blob,compiler_sha,library,timeout,entry_a,entry_b):
    r={"function":name,"status":"UNKNOWN","expanded_operations":{"before":entry_a[2]["expanded"],"after":entry_b[2]["expanded"]},
       "argument_types":entry_a[0],"return_type":entry_a[1]}
    try:
        try:smt,types,result,left,right,cs,witness,canonical,relations=query(before,after,name,raw,"module-equiv",timeout)
        except (sentinel.Unknown,ValueError,TypeError,UnicodeError,RecursionError) as err:
            r.update(status="UNSUPPORTED",reason="domain or query outside profile: "+str(err)[:180]);return r
        r.update(domain=s.strict_json(canonical),domain_sha256=pin.digest(canonical),query_sha256=pin.digest(smt),precondition_witness=s.serial_values(witness))
        solved=run_solver(before,after,name,raw,library,timeout)
        require(type(solved) is dict and set(solved)=={"precondition_status","status","model","query_sha256","z3_sha256","z3_version"} and
                solved["query_sha256"]==r["query_sha256"] and solved["z3_sha256"]==pin.Z3_SHA256 and
                solved["z3_version"]==pin.Z3_VERSION,"solver receipt identity mismatch")
        r.update(precondition_status=solved["precondition_status"],z3_sha256=solved["z3_sha256"],z3_version=solved["z3_version"])
        require(solved["precondition_status"]=="sat","precondition not confirmed satisfiable")
        if solved["status"]=="unsat":
            require(solved["model"]==[],"UNSAT with unexpected model")
            r.update(status="VERIFIED",kind="solver-relative-conditional-unsat-no-certificate");return r
        if solved["status"]!="sat":r["reason"]="solver unknown";return r
        args=solved["model"]
        require(type(args) is list and len(args)==len(types) and all(s.satisfying(x,t,c) for x,t,c in zip(args,types,cs)) and
                s.relations_satisfying(args,relations),"counterexample outside precondition or type")
        a,b=calls.concrete(left,args),calls.concrete(right,args)
        require(a!=b,"solver model does not distinguish original outcomes")
        require(tree.vm_outcome(blob,before,name,args,result)==a and tree.vm_outcome(blob,after,name,args,result)==b,
                "original VM counterexample mismatch")
        r.update(status="FAILED",kind="counterexample-replayed-on-both-pinned-original-VMs",args=s.serial_values(args),
                 violation={"before":s.serial_outcome(a),"after":s.serial_outcome(b)},vm_sha256=compiler_sha)
    except (sentinel.Unknown,OSError,TypeError,ValueError,KeyError,AttributeError,UnicodeError,RecursionError,subprocess.SubprocessError) as err:
        r["reason"]=str(err)[:256]
    return r

def inspect(before,after,raw_manifest,*,compiler=None,compiler_sha256=None,z3_library=None,timeout=2000):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","certified":False,"certificate":None,
            "functions":[],"coverage":{"total":0,"not_run":0,"VERIFIED":0,"FAILED":0,"UNKNOWN":0,"UNSUPPORTED":0}}
    try:
        require(type(timeout) is int and 1<=timeout<=contracts.MAX_TIMEOUT,"module timeout bound")
        require(compiler is not None and type(compiler_sha256) is str and base.HEX.fullmatch(compiler_sha256),"explicit trusted compiler pin required")
        p=Path(compiler);require(os.access(p,os.X_OK),"trusted compiler unavailable")
        blob=sentinel.read_bounded(p,verify_source.COMPILER_LIMIT,"compiler")
        report["compiler_sha256"]=pin.digest(blob);require(report["compiler_sha256"]==compiler_sha256,"compiler pin mismatch; not executed")
        with tempfile.TemporaryDirectory(prefix="dur-module-equivalence-") as directory:
            root=Path(directory);exe=root/"trusted";exe.write_bytes(blob);exe.chmod(0o500)
            a,report["before"]=s.admit(before,root,"before",exe,blob,compiler_sha256,"main")
            b,report["after"]=s.admit(after,root,"after",exe,blob,compiler_sha256,"main")
            try:
                entries_a,entries_b=inventory(a,b)
                report["inventory"]=list(entries_a)
                report["coverage"]["total"]=len(entries_a);report["coverage"]["not_run"]=len(entries_a)
                specs,canonical=manifest_parse(raw_manifest,entries_a)
            except (sentinel.Unknown,ValueError,TypeError,UnicodeError,RecursionError) as err:
                report.update(status="UNSUPPORTED",reason=str(err)[:256]);return report
            report.update(manifest_sha256=pin.digest(raw_manifest),canonical_manifest_sha256=pin.digest(canonical),timeout_ms=timeout,
                          expanded_operations={"before":sum(v[2]["expanded"] for v in entries_a.values()),
                                               "after":sum(v[2]["expanded"] for v in entries_b.values())})
            require(z3_library is not None,"explicit pinned Z3 library required")
            solver=sentinel.read_bounded(Path(z3_library),pin.MAX_LIBRARY,"solver")
            report["actual_z3_sha256"]=pin.digest(solver);require(report["actual_z3_sha256"]==pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            lib=root/"solver.so";lib.write_bytes(solver);lib.chmod(0o400)
            report["expected_z3_version"]=pin.Z3_VERSION
            for name,entry in entries_a.items():
                r=inspect_function(a,b,name,specs[name],blob,compiler_sha256,lib,timeout,entry,entries_b[name])
                report["functions"].append(r);report["coverage"][r["status"]]+=1;report["coverage"]["not_run"]-=1
                if "z3_version" in r:report.update(z3_sha256=r["z3_sha256"],z3_version=r["z3_version"])
            counts=report["coverage"]
            report["status"]=("FAILED" if counts["FAILED"] else "VERIFIED" if counts["VERIFIED"]==counts["total"]
                              else "UNKNOWN" if counts["UNKNOWN"] else "UNSUPPORTED")
    except (sentinel.Unknown,OSError,TypeError,ValueError,KeyError,AttributeError,UnicodeError,RecursionError,subprocess.SubprocessError) as err:
        report["reason"]=str(err)[:256]
    return report

def main():
    if sys.argv[1:]==["--_solver-worker"]:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3));resource.setrlimit(resource.RLIMIT_CPU,(13,13))
            print(json.dumps(s.worker(sys.stdin.buffer.read(pin.MAX_WORKER_INPUT+1),query_fn=query)));return 0
        except Exception:return 2
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("before",type=Path);p.add_argument("after",type=Path)
    p.add_argument("--manifest",type=Path,required=True);p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256")
    p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000);a=p.parse_args()
    try:
        raw=sentinel.read_bounded(a.manifest,contracts.MAX_MANIFEST,"equivalence manifest")
        r=inspect(a.before,a.after,raw,compiler=a.compiler,compiler_sha256=a.compiler_sha256,z3_library=a.z3_library,timeout=a.timeout_ms)
    except (sentinel.Unknown,OSError) as exc:r={"profile":PROFILE,"status":"UNKNOWN","reason":str(exc),"certified":False,"certificate":None}
    print(json.dumps(r,sort_keys=True));return {"VERIFIED":0,"FAILED":3}.get(r["status"],2)

if __name__=="__main__":sys.exit(main())
