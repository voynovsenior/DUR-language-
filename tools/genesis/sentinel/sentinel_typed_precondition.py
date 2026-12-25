"""Scoped L3/L4 precondition proofs with explicit contracts, no certificate."""
import argparse
import base64
import ctypes
import json
import itertools
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

import sentinel
import sentinel_typed_report as base
import verify_typed_scalar_tree_smt as tree
import verify_typed_i64_smt as pin
import verify_source
import conditional_scalar_calls as calls

REPORT="dur3-sentinel-conditional-report-v1"
SPEC="dur3-explicit-preconditions-v1"
SPEC_REL="dur3-explicit-preconditions-v2"
SPEC_OUTCOME="dur3-explicit-outcome-contract-v3"
TRAP_CODES={"overflow":pin.OVERFLOW,"division_by_zero":pin.ZERO,"invalid_shift":pin.SHIFT}
REL_SMT={"eq":"=","ne":"distinct","lt":"bvslt","le":"bvsle","gt":"bvsgt","ge":"bvsge"}
SCOPES={
 "contract":"L3: selected pure bounded IR8 scalar function, explicit satisfiable argument constraints; return without arithmetic trap and satisfy explicit return constraint. Solver-relative; no caller or invariant proof, L2/L5, effects, source correctness, fuel/trace, whole-program proof or certificate.",
 "equiv":"L4: selected pure bounded IR8 scalar functions, explicit satisfiable argument constraints; equal returned value or first arithmetic trap category. Solver-relative; no proof outside preconditions, callers, L2/L5, effects, source correctness, fuel/trace, whole-program proof or certificate."
}
require=sentinel.require
MAX_SPEC=8192
INT=re.compile(r"0|-?[1-9][0-9]{0,18}")

def pairs(rows):
    out={}
    for k,v in rows:
        require(k not in out,"duplicate JSON key")
        out[k]=v
    return out

def reject_constant(_):raise sentinel.Unknown("nonfinite JSON value")

def strict_json(data):
    return json.loads(data,object_pairs_hook=pairs,parse_constant=reject_constant)

def number(v):
    require(type(v) is str and INT.fullmatch(v) and pin.MIN<=int(v)<=pin.MAX,"canonical signed i64 string required")
    return int(v)

def constraint(v,typ,optional=True):
    if v is None:
        require(optional,"explicit postcondition required")
        return None
    require(type(v) is dict,"constraint must be object or null")
    if typ=="bool":
        require(set(v)=={"equals"} and type(v["equals"]) is bool,"Bool constraint requires explicit equals")
        return v["equals"]
    require(typ=="i64" and set(v)=={"min","max"},"i64 constraint requires min and max")
    lo,hi=number(v["min"]),number(v["max"]);require(lo<=hi,"empty interval")
    return lo,hi

def satisfying(value,typ,c):
    if typ=="bool":return type(value) is bool and (c is None or value is c)
    return type(value) is int and pin.MIN<=value<=pin.MAX and (c is None or c[0]<=value<=c[1])

def relations_parse(spec,types):
    if spec["profile"]==SPEC:return []
    rows=spec["relations"]
    require(type(rows) is list and (0 if spec["profile"]==SPEC_OUTCOME else 1)<=len(rows)<=4,"explicit relation count outside bound")
    result=[]
    for row in rows:
        require(type(row) is dict and set(row)=={"left","op","right"},"relation keys")
        i,op,j=row["left"],row["op"],row["right"]
        require(type(i) is int and type(j) is int and 0<=i<len(types) and 0<=j<len(types) and i!=j,
                "relation requires two distinct positional parameters")
        require(type(op) is str and op in REL_SMT and types[i]==types[j] and
                (types[i]=="i64" or op in ("eq","ne")),"relation type or operator")
        r=(i,op,j);require(r not in result,"duplicate relation");result.append(r)
    return result

def relations_satisfying(values,relations):
    for i,op,j in relations:
        a,b=values[i],values[j]
        if not {"eq":a==b,"ne":a!=b,"lt":a<b,"le":a<=b,"gt":a>b,"ge":a>=b}[op]:return False
    return True

def relation_witness(types,cs,relations):
    # Every feasible total preorder of at most four i64 variables can use
    # a lower endpoint plus at most n-1 unit steps. Assign each equality
    # class its smallest feasible value above the preceding strict class.
    require(1<=len(types)<=pin.MAX_ARGS,"relation witness arity")
    lows=[(c[0] if c is not None else pin.MIN) for t,c in zip(types,cs) if t=="i64"]
    candidates=sorted({lo+k for lo in lows for k in range(len(lows)) if lo+k<=pin.MAX})
    domains=[]
    for t,c in zip(types,cs):
        domain=(False,True) if t=="bool" else candidates
        domains.append([v for v in domain if satisfying(v,t,c)])
    for values in itertools.product(*domains):
        if relations_satisfying(values,relations):return list(values)
    raise sentinel.Unknown("relational precondition has no constructive satisfying witness")

def outcome_constraint(doc,types,result):
    require(type(doc) is dict,"explicit outcome constraint must be object")
    if doc.get("outcome")=="trapped":
        require(set(doc)=={"outcome","kind"} and type(doc["kind"]) is str and doc["kind"] in TRAP_CODES,"unsupported exact trap category")
        return {"outcome":"trapped","kind":doc["kind"]}
    require(doc.get("outcome")=="returned" and set(doc)=={"outcome","value","relations"},"invalid return outcome constraint")
    value=constraint(doc["value"],result)
    rows=doc["relations"];require(type(rows) is list and len(rows)<=4 and (value is not None or rows),"explicit return bound or relation required")
    rels=[]
    for row in rows:
        require(type(row) is dict and set(row)=={"op","arg"},"return relation keys")
        op,i=row["op"],row["arg"]
        require(type(i) is int and 0<=i<len(types) and type(op) is str and op in REL_SMT and
                result==types[i] and (result=="i64" or op in ("eq","ne")),"return relation type/operator/index")
        require((op,i) not in rels,"duplicate return relation");rels.append((op,i))
    return {"outcome":"returned","value":value,"relations":rels}

def outcome_satisfying(outcome,result,post,args):
    if not isinstance(post,dict):
        return outcome[0]=="returned" and satisfying(outcome[1],result,post)
    if post["outcome"]=="trapped":return outcome==("trapped",post["kind"])
    if outcome[0]!="returned" or not satisfying(outcome[1],result,post["value"]):return False
    return relations_satisfying([outcome[1]]+list(args),[(0,op,i+1) for op,i in post["relations"]])

def outcome_expr(value,error,result,post):
    if post["outcome"]=="trapped":return f"(= {error} {TRAP_CODES[post['kind']]})"
    clauses=[f"(= {error} {tree.OK})",expr_constraint(value,result,post["value"])]
    clauses.extend(f"({REL_SMT[op]} {value} a{i})" for op,i in post["relations"])
    return "(and "+" ".join(clauses)+")"

def spec_parse(raw,types,result,mode):
    require(type(raw) is bytes and 0<len(raw)<=MAX_SPEC,"explicit contract size bound")
    spec=strict_json(raw)
    require(type(spec) is dict and mode in SCOPES,"invalid contract or mode")
    keys={"profile","preconditions","postcondition"} if mode=="contract" else {"profile","preconditions"}
    profile=spec.get("profile")
    require(profile in (SPEC,SPEC_REL,SPEC_OUTCOME) and (profile!=SPEC_OUTCOME or mode=="contract") and
            set(spec)==(keys|{"relations"} if profile!=SPEC else keys),
            "invalid contract profile or keys")
    pre=spec["preconditions"]
    require(type(pre) is list and len(pre)==len(types),"precondition argument count")
    cs=[constraint(v,t) for v,t in zip(pre,types)]
    relations=relations_parse(spec,types)
    require(relations or any(c is not None and (t=="bool" or c!=(pin.MIN,pin.MAX)) for t,c in zip(types,cs)),
            "at least one substantive argument constraint required")
    post=(outcome_constraint(spec["postcondition"],types,result) if profile==SPEC_OUTCOME else
          constraint(spec["postcondition"],result,False)) if mode=="contract" else None
    witness=[(False if t=="bool" else 0) if c is None else c if t=="bool" else c[0] for t,c in zip(types,cs)]
    if relations:witness=relation_witness(types,cs,relations)
    require(all(satisfying(x,t,c) for x,t,c in zip(witness,types,cs)) and relations_satisfying(witness,relations),
            "precondition witness invalid")
    canonical=json.dumps(spec,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode("ascii")
    return cs,post,witness,canonical

def expr_constraint(value,typ,c):
    if c is None:return "true"
    if typ=="bool":return f"(= {value} {str(c).lower()})"
    lo,hi=c
    return f"(and (bvsle {pin.bv(lo)} {value}) (bvsle {value} {pin.bv(hi)}))"

def parse_program(ir,fn):
    try:return tree.parse(ir,fn)
    except sentinel.Unknown:return calls.parse(ir,fn)

def encode_program(program,types,result,side):
    return (calls if isinstance(program,dict) else tree).encode(program,types,result,side)

def concrete_program(program,args):
    return (calls if isinstance(program,dict) else tree).concrete(program,args)

def query(before,after,fn,raw_spec,mode,timeout):
    require(mode in SCOPES,"unsupported proof mode")
    types,result,left=parse_program(before,fn)
    right=None
    if mode=="equiv":
        rt,rr,right=parse_program(after,fn)
        require((rt,rr)==(types,result),"function signature mismatch")
    else:require(after is None,"contract mode has only one input")
    cs,post,witness,canonical=spec_parse(raw_spec,types,result,mode)
    require(type(timeout) is int and 1<=timeout<=pin.MAX_TIMEOUT_MS,"timeout outside bound")
    lines=["(set-logic QF_BV)",f"(set-option :timeout {timeout})","(set-option :produce-models true)"]
    lines += [f"(declare-const a{i} {tree.sort(t)})" for i,t in enumerate(types)]
    clauses=[expr_constraint(f"a{i}",t,c) for i,(t,c) in enumerate(zip(types,cs))]
    clauses.extend(f"({REL_SMT[op]} a{i} a{j})" for i,op,j in relations_parse(strict_json(canonical),types))
    pre="(and "+" ".join(clauses)+")"
    lines += [f"(assert {pre})","(check-sat)"] # explicitly prove nonvacuous assumptions
    l,(lv,le,_)=encode_program(left,types,result,"l");lines+=l
    if mode=="equiv":
        r,(rv,re_,_)=encode_program(right,types,result,"r");lines+=r
        violation=f"(or (distinct {le} {re_}) (and (= {le} {tree.OK}) (= {re_} {tree.OK}) (distinct {lv} {rv})))"
    elif isinstance(post,dict):violation=f"(not {outcome_expr(lv,le,result,post)})"
    else:
        violation=f"(or (distinct {le} {tree.OK}) (and (= {le} {tree.OK}) (not {expr_constraint(lv,result,post)})))"
    lines += [f"(assert {violation})","(check-sat)"]
    smt=("\n".join(lines)+"\n").encode("ascii");require(len(smt)<=pin.MAX_SMT,"SMT size bound")
    return smt,types,result,left,right,cs,post,witness,canonical

def worker(payload,query_fn=query):
    require(platform.system()=="Linux" and platform.machine()=="x86_64","unsupported solver host")
    require(type(payload) is bytes and len(payload)<=pin.MAX_WORKER_INPUT,"worker input bound")
    req=strict_json(payload)
    require(type(req) is dict and set(req)=={"before","after","function","spec","mode","library","timeout"},"worker request keys")
    before=base64.b64decode(req["before"],validate=True)
    after=None if req["after"] is None else base64.b64decode(req["after"],validate=True)
    raw_spec=base64.b64decode(req["spec"],validate=True)
    smt,types,*_=query_fn(before,after,req["function"],raw_spec,req["mode"],req["timeout"])
    blob=sentinel.read_bounded(Path(req["library"]),pin.MAX_LIBRARY,"solver")
    require(pin.digest(blob)==pin.Z3_SHA256,"solver binary hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"libz3.so.4";path.write_bytes(blob)
        lib=ctypes.CDLL(str(path))
        lib.Z3_get_full_version.restype=ctypes.c_char_p
        version=lib.Z3_get_full_version().decode("ascii");require(version==pin.Z3_VERSION,"solver version mismatch")
        lib.Z3_mk_config.restype=ctypes.c_void_p
        lib.Z3_mk_context.argtypes=[ctypes.c_void_p];lib.Z3_mk_context.restype=ctypes.c_void_p
        lib.Z3_del_config.argtypes=[ctypes.c_void_p];lib.Z3_del_context.argtypes=[ctypes.c_void_p]
        lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
        cfg=lib.Z3_mk_config();ctx=lib.Z3_mk_context(cfg);lib.Z3_del_config(cfg)
        try:
            statuses=lib.Z3_eval_smtlib2_string(ctx,smt).decode("ascii").split()
            require(len(statuses)==2 and all(x in ("sat","unsat","unknown") for x in statuses),"unexpected solver result")
            pre,status=statuses;args=[]
            if pre=="sat" and status=="sat" and types:
                values=lib.Z3_eval_smtlib2_string(ctx,("(get-value ("+" ".join(f"a{i}" for i in range(len(types)))+"))").encode()).decode("ascii").strip()
                require(values.startswith("(") and values.endswith(")"),"unexpected solver model")
                inner=values[1:-1];pattern=r"\(a([0-9]+) (#x[0-9a-f]{16}|#b[01]{64}|true|false)\)"
                matches=re.findall(pattern,inner)
                require(not re.sub(pattern,"",inner).strip() and len(matches)==len(types)
                        and [int(i) for i,_ in matches]==list(range(len(types))),"unexpected solver model")
                for t,(_,v) in zip(types,matches):
                    if t=="bool":require(v in ("true","false"),"model type mismatch");args.append(v=="true")
                    else:
                        require(v.startswith(("#x","#b")),"model type mismatch")
                        x=int(v[2:],16 if v[1]=="x" else 2);args.append(x if x<=pin.MAX else x-(1<<64))
            return {"precondition_status":pre,"status":status,"model":args,"query_sha256":pin.digest(smt),"z3_sha256":pin.digest(blob),"z3_version":version}
        finally:lib.Z3_del_context(ctx)

def run_solver(before,after,fn,raw_spec,mode,library,timeout):
    req={"before":base64.b64encode(before).decode(),"after":None if after is None else base64.b64encode(after).decode(),
         "spec":base64.b64encode(raw_spec).decode(),"function":fn,"mode":mode,"library":str(Path(library).resolve()),"timeout":timeout}
    payload=json.dumps(req).encode();require(len(payload)<=pin.MAX_WORKER_INPUT,"worker input bound")
    code,out=pin.bounded_run([sys.executable,str(Path(__file__).resolve()),"--_solver-worker"],2*timeout/1000+3,
                            env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","PYTHONNOUSERSITE":"1"},payload=payload)
    require(code==0,"solver worker refused or timed out")
    return strict_json(out)

def serial_values(values):return [x if type(x) is bool else str(x) for x in values]
def serial_outcome(value):
    kind,v=value
    return [kind,str(v) if type(v) is int else v]

def admit(path,root,label,exe,blob,pin_sha,fn):
    p=Path(path);s=p.suffix;require(s in (".dur",".durir"),"unsupported input extension")
    raw=sentinel.read_bounded(p,sentinel.MAX_SOURCE if s==".dur" else sentinel.MAX_IR,"input")
    snap=root/(label+s);snap.write_bytes(raw);snap.chmod(0o400)
    receipt=base.inspect_report(snap,compiler=exe,compiler_sha256=pin_sha,function=fn)
    require(receipt["levels"]["L1"]["status"]=="VERIFIED","trusted compiler did not admit input")
    ir=verify_source.lower_snapshot(blob,raw,typed=True) if s==".dur" else raw
    require(receipt.get("ir_sha256")==pin.digest(ir),"canonical IR identity mismatch")
    return ir,{"kind":"source" if s==".dur" else "canonical-ir","input_sha256":pin.digest(raw),
               "ir_sha256":pin.digest(ir),"admission":"VERIFIED"}

def inspect(mode,before,after,raw_spec,*,compiler=None,compiler_sha256=None,function="main",z3_library=None,timeout=2000):
    report={"profile":REPORT,"mode":mode,"level":{"contract":"L3","equiv":"L4"}.get(mode),
            "scope":SCOPES.get(mode,"unsupported proof mode"),"status":"UNKNOWN","certified":False,"certificate":None,"function":function}
    try:
        require(mode in SCOPES,"unknown mode")
        require((after is not None)==(mode=="equiv"),"wrong input count for proof mode")
        require(type(timeout) is int and 1<=timeout<=pin.MAX_TIMEOUT_MS,"invalid solver timeout")
        require(compiler is not None and type(compiler_sha256) is str and base.HEX.fullmatch(compiler_sha256),"explicit trusted compiler pin required")
        p=Path(compiler);require(os.access(p,os.X_OK),"trusted compiler unavailable")
        blob=sentinel.read_bounded(p,verify_source.COMPILER_LIMIT,"compiler")
        report["compiler_sha256"]=pin.digest(blob);require(report["compiler_sha256"]==compiler_sha256,"compiler pin mismatch; not executed")
        with tempfile.TemporaryDirectory(prefix="dur-conditional-report-") as directory:
            root=Path(directory);exe=root/"trusted";exe.write_bytes(blob);exe.chmod(0o500)
            ir_a,report["before"]=admit(before,root,"before",exe,blob,compiler_sha256,function)
            ir_b=None
            if mode=="equiv":ir_b,report["after"]=admit(after,root,"after",exe,blob,compiler_sha256,function)
            try:
                smt,types,result,left,right,cs,post,witness,canonical=query(ir_a,ir_b,function,raw_spec,mode,timeout)
            except (sentinel.Unknown,ValueError,TypeError,UnicodeError,RecursionError) as err:
                report.update(status="UNSUPPORTED",reason="contract or IR outside profile: "+str(err)[:180]);return report
            if isinstance(post,dict):
                report["scope"]=report["scope"].replace("return without arithmetic trap and satisfy explicit return constraint",
                    "satisfy explicit returned value/argument relation without trap, or exact first arithmetic trap category")
                report["outcome_contract"]=post["outcome"]
            if isinstance(left,dict) or isinstance(right,dict):
                report["scope"]+=" Bounded acyclic pure calls (up to 8 non-main functions, 8 call frames, 1024 syntactically expanded operations); first argument trap before callee, selected branch only."
                report["call_expansion"]={"before":left["expanded"] if isinstance(left,dict) else None,
                                          "after":right["expanded"] if isinstance(right,dict) else None}
                local_counts={"before":left["bindings"] if isinstance(left,dict) else 0,
                              "after":right["bindings"] if isinstance(right,dict) else 0}
                if any(local_counts.values()):
                    report["scope"]+=" Up to eight sequential immutable eager root bindings per function, including checked initializers; unused initializer traps preserved; no branch-local bindings or mutation."
                    report["local_bindings"]=local_counts
            relations=relations_parse(strict_json(canonical),types)
            if relations:
                report["scope"]+=" Up to four same-type positional argument relations conjoined with intervals/Bool constraints; signed i64 ordered comparisons, Bool equality/inequality; constructive nonvacuity witness."
                report["argument_relations"]=len(relations)
            report.update(spec_sha256=pin.digest(raw_spec),canonical_spec_sha256=pin.digest(canonical),spec=strict_json(canonical),
                          precondition_witness=serial_values(witness),query_sha256=pin.digest(smt))
            require(z3_library is not None,"explicit pinned Z3 library required")
            solver=sentinel.read_bounded(Path(z3_library),pin.MAX_LIBRARY,"solver")
            report["actual_z3_sha256"]=pin.digest(solver);require(report["actual_z3_sha256"]==pin.Z3_SHA256,"Z3 pin mismatch; not loaded")
            lib=root/"solver.so";lib.write_bytes(solver);lib.chmod(0o400)
            solved=run_solver(ir_a,ir_b,function,raw_spec,mode,lib,timeout)
            require(type(solved) is dict and set(solved)=={"precondition_status","status","model","query_sha256","z3_sha256","z3_version"}
                    and solved["query_sha256"]==report["query_sha256"] and solved["z3_sha256"]==pin.Z3_SHA256
                    and solved["z3_version"]==pin.Z3_VERSION,"solver receipt identity mismatch")
            report["precondition_status"]=solved["precondition_status"]
            require(solved["precondition_status"]=="sat","precondition not confirmed satisfiable")
            report.update(z3_sha256=pin.Z3_SHA256,z3_version=pin.Z3_VERSION)
            if solved["status"]=="unsat":
                require(solved["model"]==[],"UNSAT with unexpected model")
                report.update(status="VERIFIED",kind="solver-relative-conditional-unsat-no-certificate");return report
            if solved["status"]!="sat":report["reason"]="solver unknown";return report
            args=solved["model"]
            require(type(args) is list and len(args)==len(types) and all(satisfying(x,t,c) for x,t,c in zip(args,types,cs))
                    and relations_satisfying(args,relations),"counterexample violates precondition or argument type")
            a=concrete_program(left,args)
            require(tree.vm_outcome(blob,ir_a,function,args,result)==a,"counterexample original VM mismatch")
            if mode=="equiv":
                b=concrete_program(right,args);require(a!=b,"solver model does not distinguish outcomes")
                require(tree.vm_outcome(blob,ir_b,function,args,result)==b,"counterexample second original VM mismatch")
                violation={"before":serial_outcome(a),"after":serial_outcome(b)}
            else:
                require(not outcome_satisfying(a,result,post,args),"solver model does not violate postcondition")
                violation={"before":serial_outcome(a),"postcondition_satisfied":False}
            report.update(status="FAILED",kind="counterexample-replayed-on-pinned-original-VM",
                          args=serial_values(args),violation=violation,vm_sha256=compiler_sha256)
    except (sentinel.Unknown,OSError,TypeError,ValueError,KeyError,AttributeError,UnicodeError,RecursionError,subprocess.SubprocessError) as err:
        report["reason"]=str(err)[:256]
    return report

def main():
    if sys.argv[1:]==["--_solver-worker"]:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3));resource.setrlimit(resource.RLIMIT_CPU,(13,13))
            print(json.dumps(worker(sys.stdin.buffer.read(pin.MAX_WORKER_INPUT+1))));return 0
        except Exception:return 2
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=SCOPES);p.add_argument("before",type=Path);p.add_argument("after",type=Path,nargs="?")
    p.add_argument("--spec",type=Path,required=True);p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256");p.add_argument("--function",default="main");p.add_argument("--z3-library",type=Path);p.add_argument("--timeout-ms",type=int,default=2000)
    a=p.parse_args()
    try:
        raw=sentinel.read_bounded(a.spec,MAX_SPEC,"contract")
        r=inspect(a.mode,a.before,a.after,raw,compiler=a.compiler,compiler_sha256=a.compiler_sha256,function=a.function,z3_library=a.z3_library,timeout=a.timeout_ms)
    except (sentinel.Unknown,OSError) as exc:r={"profile":REPORT,"status":"UNKNOWN","reason":str(exc),"certified":False,"certificate":None}
    print(json.dumps(r,sort_keys=True));return {"VERIFIED":0,"FAILED":3}.get(r["status"],2)

if __name__=="__main__":sys.exit(main())
