"""Whole bounded pure IR8 module coverage with explicit per-function L3 contracts."""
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
import sentinel_typed_precondition as s
import sentinel_typed_report as base
import verify_typed_scalar_tree_smt as tree
import verify_typed_i64_smt as pin
import verify_source

PROFILE="dur3-sentinel-module-contract-report-v1"
MANIFEST="dur3-module-contract-manifest-v1"
NULLARY="dur3-nullary-contract-v1"
NULLARY_OUTCOME="dur3-nullary-outcome-contract-v2"
SCOPE=("L3 per-function coverage of the entire admitted bounded pure canonical IR8 module; explicit satisfiable "
       "argument domains, no arithmetic trap and explicit return constraint. Calls fully expanded, no callee contract assumptions. "
       "Solver-relative. No proof of inputs outside domains, callsite contract adherence, source lowering, memory, machine instructions, "
       "effects, fuel/trace, termination beyond bounded admitted graph, whole-program properties or certificate.")
MAX_MANIFEST=65536
MAX_TIMEOUT=5000
require=sentinel.require

def contract_spec(raw,types,result):
    if types:return s.spec_parse(raw,types,result,"contract")
    require(type(raw) is bytes and 0<len(raw)<=s.MAX_SPEC,"nullary contract size")
    doc=s.strict_json(raw)
    require(type(doc) is dict and set(doc)=={"profile","preconditions","postcondition"} and
            doc["profile"] in (NULLARY,NULLARY_OUTCOME) and doc["preconditions"]==[],"explicit nullary postcondition contract required")
    post=s.outcome_constraint(doc["postcondition"],[],result) if doc["profile"]==NULLARY_OUTCOME else s.constraint(doc["postcondition"],result,False)
    canonical=json.dumps(doc,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return [],post,[],canonical

def query(before,after,fn,raw_spec,mode,timeout):
    require(mode=="module-func" and after is None,"invalid module worker mode")
    require(type(timeout) is int and 1<=timeout<=MAX_TIMEOUT,"module timeout limit")
    entries=calls.parse(before,None,whole=True);require(fn in entries,"unknown function")
    types,result,program=entries[fn]
    cs,post,witness,canonical=contract_spec(raw_spec,types,result)
    relations=s.relations_parse(s.strict_json(canonical),types) if types else []
    lines=["(set-logic QF_BV)",f"(set-option :timeout {timeout})","(set-option :produce-models true)"]
    lines += [f"(declare-const a{i} {tree.sort(t)})" for i,t in enumerate(types)]
    clauses=[s.expr_constraint(f"a{i}",t,c) for i,(t,c) in enumerate(zip(types,cs))]
    clauses.extend(f"({s.REL_SMT[op]} a{i} a{j})" for i,op,j in relations)
    pre="(and "+" ".join(clauses)+")" if len(clauses)>1 else clauses[0] if clauses else "true"
    lines += [f"(assert {pre})","(check-sat)"]
    enc,(v,e,_)=calls.encode(program,types,result,"m");lines+=enc
    if isinstance(post,dict):lines += [f"(assert (not {s.outcome_expr(v,e,result,post)}))","(check-sat)"]
    else:lines += [f"(assert (or (distinct {e} {tree.OK}) (and (= {e} {tree.OK}) (not {s.expr_constraint(v,result,post)}))))","(check-sat)"]
    smt=("\n".join(lines)+"\n").encode("ascii");require(len(smt)<=pin.MAX_SMT,"SMT size bound")
    return smt,types,result,program,cs,post,witness,canonical,relations

def run_solver(ir,fn,raw_spec,library,timeout):
    req={"before":base64.b64encode(ir).decode(),"after":None,"function":fn,
         "spec":base64.b64encode(raw_spec).decode(),"mode":"module-func","library":str(Path(library).resolve()),"timeout":timeout}
    payload=json.dumps(req).encode();require(len(payload)<=pin.MAX_WORKER_INPUT,"worker input bound")
    code,out=pin.bounded_run([sys.executable,str(Path(__file__).resolve()),"--_solver-worker"],2*timeout/1000+3,
                            env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","PYTHONNOUSERSITE":"1"},payload=payload)
    require(code==0,"solver worker refused or timed out")
    return s.strict_json(out)

def manifest_parse(raw,entries):
    require(type(raw) is bytes and 0<len(raw)<=MAX_MANIFEST,"manifest size")
    doc=s.strict_json(raw)
    require(type(doc) is dict and set(doc)=={"profile","functions"} and doc["profile"]==MANIFEST,"manifest profile or keys")
    functions=doc["functions"]
    require(type(functions) is dict and set(functions)==set(entries),"manifest must cover the exact entire function inventory")
    encoded={n:json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii") for n,v in functions.items()}
    require(all(len(v)<=s.MAX_SPEC for v in encoded.values()),"function contract size")
    return encoded,json.dumps(doc,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")

def inspect_function(ir,name,raw,blob,compiler_sha,library,timeout,entry):
    r={"function":name,"status":"UNKNOWN","expanded_operations":entry[2]["expanded"],"argument_types":entry[0],"return_type":entry[1]}
    try:
        try:smt,types,result,program,cs,post,witness,canonical,relations=query(ir,None,name,raw,"module-func",timeout)
        except (sentinel.Unknown,ValueError,TypeError,UnicodeError,RecursionError) as err:
            r.update(status="UNSUPPORTED",reason="contract or query outside profile: "+str(err)[:180]);return r
        r.update(contract=s.strict_json(canonical),contract_sha256=pin.digest(canonical),query_sha256=pin.digest(smt),precondition_witness=s.serial_values(witness))
        if isinstance(post,dict):r["outcome_contract"]=post["outcome"]
        solved=run_solver(ir,name,raw,library,timeout)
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
        outcome=calls.concrete(program,args)
        require(not s.outcome_satisfying(outcome,result,post,args),"solver model does not violate contract")
        require(tree.vm_outcome(blob,ir,name,args,result)==outcome,"original VM witness mismatch")
        r.update(status="FAILED",kind="counterexample-replayed-on-pinned-original-VM",args=s.serial_values(args),
                 violation=s.serial_outcome(outcome),vm_sha256=compiler_sha)
    except (sentinel.Unknown,OSError,TypeError,ValueError,KeyError,AttributeError,UnicodeError,RecursionError,subprocess.SubprocessError) as err:
        r["reason"]=str(err)[:256]
    return r

def inspect(path,raw_manifest,*,compiler=None,compiler_sha256=None,z3_library=None,timeout=2000):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","certified":False,"certificate":None,
            "functions":[],"coverage":{"total":0,"not_run":0,"VERIFIED":0,"FAILED":0,"UNKNOWN":0,"UNSUPPORTED":0}}
    try:
        require(type(timeout) is int and 1<=timeout<=MAX_TIMEOUT,"module timeout bound")
        require(compiler is not None and type(compiler_sha256) is str and base.HEX.fullmatch(compiler_sha256),"explicit trusted compiler pin required")
        p=Path(compiler);require(os.access(p,os.X_OK),"trusted compiler unavailable")
        blob=sentinel.read_bounded(p,verify_source.COMPILER_LIMIT,"compiler")
        report["compiler_sha256"]=pin.digest(blob);require(report["compiler_sha256"]==compiler_sha256,"compiler pin mismatch; not executed")
        with tempfile.TemporaryDirectory(prefix="dur-module-contract-") as directory:
            root=Path(directory);exe=root/"trusted";exe.write_bytes(blob);exe.chmod(0o500)
            ir,report["input"]=s.admit(path,root,"module",exe,blob,compiler_sha256,"main")
            try:
                entries=calls.parse(ir,None,whole=True)
                report["inventory"]=list(entries)
                report["coverage"]["total"]=len(entries);report["coverage"]["not_run"]=len(entries)
                specs,canonical=manifest_parse(raw_manifest,entries)
            except (sentinel.Unknown,ValueError,TypeError,UnicodeError,RecursionError) as err:
                report.update(status="UNSUPPORTED",reason=str(err)[:256]);return report
            if any(type(s.strict_json(v)) is dict and s.strict_json(v).get("profile") in (s.SPEC_OUTCOME,NULLARY_OUTCOME) for v in specs.values()):
                report["scope"]=report["scope"].replace("no arithmetic trap and explicit return constraint",
                    "explicit return/no-trap value or argument relations, or exact first arithmetic trap category")
            report.update(manifest_sha256=pin.digest(raw_manifest),canonical_manifest_sha256=pin.digest(canonical),timeout_ms=timeout,
                          expanded_operations=sum(v[2]["expanded"] for v in entries.values()))
            require(z3_library is not None,"explicit pinned Z3 library required")
            solver=sentinel.read_bounded(Path(z3_library),pin.MAX_LIBRARY,"solver")
            report["actual_z3_sha256"]=pin.digest(solver);require(report["actual_z3_sha256"]==pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            lib=root/"solver.so";lib.write_bytes(solver);lib.chmod(0o400)
            report["expected_z3_version"]=pin.Z3_VERSION
            for name,entry in entries.items():
                r=inspect_function(ir,name,specs[name],blob,compiler_sha256,lib,timeout,entry)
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
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("input",type=Path);p.add_argument("--manifest",type=Path,required=True)
    p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256");p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000)
    a=p.parse_args()
    try:
        raw=sentinel.read_bounded(a.manifest,MAX_MANIFEST,"contract manifest")
        r=inspect(a.input,raw,compiler=a.compiler,compiler_sha256=a.compiler_sha256,z3_library=a.z3_library,timeout=a.timeout_ms)
    except (sentinel.Unknown,OSError) as exc:r={"profile":PROFILE,"status":"UNKNOWN","reason":str(exc),"certified":False,"certificate":None}
    print(json.dumps(r,sort_keys=True));return {"VERIFIED":0,"FAILED":3}.get(r["status"],2)

if __name__=="__main__":sys.exit(main())
