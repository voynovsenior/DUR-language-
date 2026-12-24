#!/usr/bin/env python3
"""Independent bounded QF_BV proof of mixed i64/Bool terminal trees."""
import argparse
import base64
import ctypes
import json
from pathlib import Path
import platform
import re
import sys
import tempfile

import sentinel
import verify_ir_equivalence as scalar
import verify_source
import verify_typed_i64_smt as pin

PROFILE="dur3-l4-ir8-scalar-terminal-tree-qfbv-z3-v1"
SCOPE=("Selected pure canonical IR8 i64/Bool terminal tree; same value or first arithmetic "
       "trap category, selected branches only. No locals, calls, effects, source, native, "
       "whole-program, fuel, or trace proof; solver-relative, not a certificate.")
MAX_DEPTH=8
OK=pin.OK
require=sentinel.require
COMPARE={"eq","ne","lt","le","gt","ge"}
BRANCH=re.compile(r"brfalse (0|[1-9][0-9]{0,2})")


def validate(ops,types,result,start,end,depth=0):
    stack=[]
    def pop(expected=None):
        require(bool(stack),"operand underflow")
        t=stack.pop()
        require(expected is None or t==expected,"operand type mismatch")
        return t
    for pc in range(start,end):
        row=ops[pc]; op=row[0]
        if op=="arg": stack.append(types[row[1]])
        elif op=="const": stack.append("i64")
        elif op=="bool": stack.append("bool")
        elif op in scalar.UNARY: pop("i64"); stack.append("i64")
        elif op in scalar.BINARY: pop("i64"); pop("i64"); stack.append("i64")
        elif op=="not": pop("bool"); stack.append("bool")
        elif op in COMPARE:
            t=pop()
            require(op in ("eq","ne") or t=="i64","ordered comparison requires i64")
            pop(t); stack.append("bool")
        elif op=="brfalse":
            target=row[1]
            require(stack==["bool"] and pc>start and pc+1<target<end and depth<MAX_DEPTH,
                    "invalid terminal branch or depth boundary")
            validate(ops,types,result,pc+1,target,depth+1)
            validate(ops,types,result,target,end,depth+1)
            return
        elif op=="ret":
            require(pc>start and pc+1==end and stack==[result],"invalid terminal return")
            return
        else: raise sentinel.Unknown("unsupported operation")
    raise sentinel.Unknown("missing terminal return")


def parse(ir,function):
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"IR size or terminator")
    require(isinstance(function,str) and sentinel.ir5_name_ok(function,True),"selected name")
    lines=ir[:-1].decode("ascii").split("\n")
    require(lines[0]=="DURIR 8 i64-bool-checked","noncanonical typed header")
    i=1; previous=""; functions={}
    while i<len(lines):
        fields=lines[i].split(" "); i+=1
        require(5<=len(fields)<=5+pin.MAX_ARGS and fields[0]=="fn","invalid function header")
        name=fields[1]; result=fields[4]; params=fields[5:]
        require(len(functions)<2 and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result in ("i64","bool") and all(p.count(":")==1 for p in params),"invalid signature")
        pairs=[p.split(":") for p in params]
        require(len(set(p[0] for p in pairs))==len(pairs) and
                all(sentinel.ir5_name_ok(p[0],False) and p[1] in ("i64","bool") for p in pairs),"invalid parameters")
        types=[p[1] for p in pairs]
        require(name!="main" or (not types and result=="i64"),"main signature")
        require(scalar.SPAN.fullmatch(fields[2]) and scalar.SPAN.fullmatch(fields[3]) and
                0<=int(fields[2])<int(fields[3])<=sentinel.MAX_SOURCE,"invalid source span")
        previous=name; ops=[]
        while i<len(lines) and lines[i]!="end":
            row=lines[i]; i+=1
            require(len(ops)<pin.MAX_OPS,"operation limit")
            if row in scalar.UNARY|scalar.BINARY|COMPARE|{"not","ret"}: ops.append((row,))
            elif row in ("bool true","bool false"): ops.append(("bool",row=="bool true"))
            elif (m:=scalar.ARG.fullmatch(row)):
                n=int(m[1]); require(n<len(types),"argument outside signature"); ops.append(("arg",n))
            elif (m:=scalar.INT.fullmatch(row)):
                n=int(m[1]); require(pin.MIN<=n<=pin.MAX,"i64 literal range"); ops.append(("const",n))
            elif (m:=BRANCH.fullmatch(row)): ops.append(("brfalse",int(m[1])))
            else: raise sentinel.Unknown("unsupported tree instruction")
        require(i<len(lines),"unterminated function")
        i+=1
        validate(ops,types,result,0,len(ops))
        functions[name]=(types,result,ops)
    if function=="main": require(set(functions)=={"main"},"selected main requires one function")
    else:
        require(set(functions)=={"main",function} and functions["main"]==([],"i64",[("const",0),("ret",)]),
                "selected leaf requires trivial main")
    return functions[function]


def sort(t): return "Bool" if t=="bool" else "(_ BitVec 64)"


def encode(ops,types,result,side):
    out=[]
    def define(pc,value,error,t):
        v,e=f"{side}v{pc}",f"{side}e{pc}"
        out.extend((f"(define-fun {v} () {sort(t)} {value})",f"(define-fun {e} () (_ BitVec 2) {error})"))
        return v,e,t
    def tree(start,end):
        stack=[]
        for pc in range(start,end):
            op,*args=ops[pc]
            if op=="arg": stack.append((f"a{args[0]}",OK,types[args[0]])); continue
            if op=="const": stack.append((pin.bv(args[0]),OK,"i64")); continue
            if op=="bool": stack.append((str(args[0]).lower(),OK,"bool")); continue
            if op=="ret": return stack.pop()
            if op=="brfalse":
                c,ce,_=stack.pop()
                y,ye,_=tree(pc+1,args[0]); n,ne,_=tree(args[0],end)
                return define(pc,f"(ite {c} {y} {n})",
                              f"(ite (distinct {ce} {OK}) {ce} (ite {c} {ye} {ne}))",result)
            if op in scalar.UNARY|{"not"}:
                a,ae,t=stack.pop()
                v,own=(f"(not {a})",OK) if op=="not" else pin.term(op,a)
                error=f"(ite (distinct {ae} {OK}) {ae} {own})"
            else:
                b,be,_=stack.pop(); a,ae,t=stack.pop()
                if op in COMPARE:
                    smtop={"eq":"=","ne":"distinct","lt":"bvslt","le":"bvsle","gt":"bvsgt","ge":"bvsge"}[op]
                    v,own,t=f"({smtop} {a} {b})",OK,"bool"
                else: v,own=pin.term(op,a,b)
                error=f"(ite (distinct {ae} {OK}) {ae} (ite (distinct {be} {OK}) {be} {own}))"
            stack.append(define(pc,v,error,t))
        raise sentinel.Unknown("invalid admitted tree")
    root=tree(0,len(ops))
    return out,root


def query(before,after,function,timeout):
    lt,lr,left=parse(before,function); rt,rr,right=parse(after,function)
    require(lt==rt and lr==rr,"signature mismatch")
    require(any(op[0]=="brfalse" for op in left+right),"tree profile requires terminal branch")
    require(type(timeout) is int and 1<=timeout<=pin.MAX_TIMEOUT_MS,"timeout outside bound")
    lines=["(set-logic QF_BV)",f"(set-option :timeout {timeout})","(set-option :produce-models true)"]
    lines += [f"(declare-const a{i} {sort(t)})" for i,t in enumerate(lt)]
    l,(lv,le,_)=encode(left,lt,lr,"l"); r,(rv,re_,_)=encode(right,rt,rr,"r")
    lines+=l+r+[f"(assert (or (distinct {le} {re_}) (and (= {le} {OK}) (= {re_} {OK}) (distinct {lv} {rv}))))","(check-sat)"]
    smt=("\n".join(lines)+"\n").encode("ascii")
    require(len(smt)<=pin.MAX_SMT,"SMT size bound")
    return smt,lt,lr,left,right


def concrete(ops,args):
    stack=[]; pc=0
    while pc<len(ops):
        op,*a=ops[pc]; pc+=1
        if op=="arg": stack.append(args[a[0]])
        elif op in ("const","bool"): stack.append(a[0])
        elif op=="ret": return "returned",stack.pop()
        elif op=="brfalse":
            if not stack.pop(): pc=a[0]
        elif op=="not": stack.append(not stack.pop())
        elif op in COMPARE:
            b=stack.pop(); x=stack.pop()
            stack.append({"eq":x==b,"ne":x!=b,"lt":x<b,"le":x<=b,"gt":x>b,"ge":x>=b}[op])
        else:
            b=None if op in scalar.UNARY else stack.pop(); x=stack.pop()
            v=scalar.checked_constant(op,x,b)
            if v is None:
                if op in ("div","rem") and b==0: kind="division_by_zero"
                elif op in ("shl","shr") and not 0<=b<=63: kind="invalid_shift"
                else: kind="overflow"
                return "trapped",kind
            stack.append(v)
    raise sentinel.Unknown("no concrete terminal")


def worker(payload):
    require(platform.system()=="Linux" and platform.machine()=="x86_64","unsupported solver host")
    require(len(payload)<=pin.MAX_WORKER_INPUT,"worker input bound")
    req=json.loads(payload)
    before=base64.b64decode(req["before"],validate=True)
    after=base64.b64decode(req["after"],validate=True)
    smt,types,_,_,_=query(before,after,req["function"],req["timeout"])
    blob=sentinel.read_bounded(Path(req["library"]),pin.MAX_LIBRARY,"solver")
    require(pin.digest(blob)==pin.Z3_SHA256,"solver binary hash mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"libz3.so.4"; path.write_bytes(blob)
        lib=ctypes.CDLL(str(path))
        lib.Z3_get_full_version.restype=ctypes.c_char_p
        version=lib.Z3_get_full_version().decode("ascii")
        require(version==pin.Z3_VERSION,"solver version mismatch")
        lib.Z3_mk_config.restype=ctypes.c_void_p
        lib.Z3_mk_context.argtypes=[ctypes.c_void_p]; lib.Z3_mk_context.restype=ctypes.c_void_p
        lib.Z3_del_config.argtypes=[ctypes.c_void_p]
        lib.Z3_del_context.argtypes=[ctypes.c_void_p]
        lib.Z3_eval_smtlib2_string.argtypes=[ctypes.c_void_p,ctypes.c_char_p]
        lib.Z3_eval_smtlib2_string.restype=ctypes.c_char_p
        cfg=lib.Z3_mk_config(); ctx=lib.Z3_mk_context(cfg); lib.Z3_del_config(cfg)
        try:
            status=lib.Z3_eval_smtlib2_string(ctx,smt).decode("ascii").strip()
            require(status in ("sat","unsat","unknown"),"unexpected solver result")
            model=[]
            if status=="sat" and types:
                values=lib.Z3_eval_smtlib2_string(ctx,("(get-value ("+" ".join(f"a{i}" for i in range(len(types)))+"))").encode()).decode("ascii")
                matches=re.findall(r"\(a([0-9]+) (#x[0-9a-f]{16}|#b[01]{64}|true|false)\)",values)
                require(len(matches)==len(types) and [int(i) for i,_ in matches]==list(range(len(types))),"unexpected solver model")
                for t,(_,v) in zip(types,matches):
                    if t=="bool":
                        require(v in ("true","false"),"model type mismatch")
                        model.append(v=="true")
                    else:
                        require(v.startswith(("#x","#b")),"model type mismatch")
                        x=int(v[2:],16 if v[1]=="x" else 2)
                        model.append(x if x<=pin.MAX else x-(1<<64))
            return {"status":status,"model":model,"query_sha256":pin.digest(smt),"z3_version":version}
        finally: lib.Z3_del_context(ctx)


def run_solver(before,after,function,library,timeout):
    payload=json.dumps({"before":base64.b64encode(before).decode(),"after":base64.b64encode(after).decode(),
                        "function":function,"library":str(Path(library).resolve()),"timeout":timeout}).encode()
    code,out=pin.bounded_run([sys.executable,str(Path(__file__).resolve()),"--_solver-worker"],timeout/1000+3,
                         env={"PATH":"/usr/bin:/bin","LANG":"C","LC_ALL":"C","PYTHONNOUSERSITE":"1"},payload=payload)
    require(code==0,"solver worker refused or failed")
    return json.loads(out)


def vm_outcome(blob,ir,function,args,result):
    with tempfile.TemporaryDirectory() as tmp:
        exe=Path(tmp)/"dur-genesis"; exe.write_bytes(blob); exe.chmod(0o700)
        program=Path(tmp)/"program.durir"; program.write_bytes(ir)
        cmd=[str(exe),"typed","run",str(program),"--function",function,"--fuel","65536","--trace","0"]
        for a in args: cmd+=["--arg",str(a).lower()]
        code,out=pin.bounded_run(cmd,10,cwd=tmp)
        require(code==0,"trusted VM failed")
        value=json.loads(out)
        require(isinstance(value,dict) and value.get("profile")=="genesis-typed-vm-v1","unexpected VM profile")
        if value.get("outcome")=="returned":
            payload=value.get("value")
            require(isinstance(payload,dict),"invalid VM return payload")
            v=payload.get("int" if result=="i64" else "bool")
            if result=="bool":
                require(type(v) is bool,"invalid VM Bool")
                return "returned",v
            require(isinstance(v,str) and re.fullmatch(r"0|-?[1-9][0-9]{0,18}",v) and pin.MIN<=int(v)<=pin.MAX,"invalid VM i64")
            return "returned",int(v)
        if value.get("outcome")=="trapped":
            trap=value.get("trap")
            require(isinstance(trap,dict),"invalid VM trap payload")
            kind=trap.get("kind")
            require(kind in ("overflow","division_by_zero","invalid_shift"),"unexpected VM trap")
            return "trapped",kind
        raise sentinel.Unknown("unexpected VM outcome")


def compare(before,after,function="main",*,library=pin.DEFAULT_Z3,dur=None,timeout=2000):
    report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN"}
    try:
        smt,types,result,left,right=query(before,after,function,timeout)
        report.update(before_ir_sha256=pin.digest(before),after_ir_sha256=pin.digest(after),function=function)
        solved=run_solver(before,after,function,library,timeout)
        require(solved["query_sha256"]==pin.digest(smt) and solved["z3_version"]==pin.Z3_VERSION,"solver response mismatch")
        report.update(query_sha256=pin.digest(smt),z3_sha256=pin.Z3_SHA256,z3_version=pin.Z3_VERSION)
        if solved["status"]=="unsat":
            report.update(status="SOLVER_UNSAT_EQUIVALENT",kind="solver-relative-qfbv-terminal-tree-unsat-no-certificate")
        elif solved["status"]=="sat":
            args=solved["model"]
            require(len(args)==len(types) and all(type(x) is bool if t=="bool" else
                    type(x) is int and pin.MIN<=x<=pin.MAX for t,x in zip(types,args)),"model type/arity")
            a,b=concrete(left,args),concrete(right,args)
            require(a!=b,"solver model mismatch")
            require(dur is not None,"SAT requires trusted actual DUR VM witness")
            blob=sentinel.read_bounded(Path(dur),verify_source.COMPILER_LIMIT,"compiler")
            require(vm_outcome(blob,before,function,args,result)==a and vm_outcome(blob,after,function,args,result)==b,"VM witness mismatch")
            report["vm_sha256"]=pin.digest(blob)
            report.update(status="CHECKED_COUNTEREXAMPLE",args=[x if type(x) is bool else str(x) for x in args],before=list(a),after=list(b))
        else: report["reason"]="solver unknown"
    except (sentinel.Unknown,OSError,ValueError,TypeError,KeyError,UnicodeError,pin.subprocess.SubprocessError) as e:
        report["reason"]=str(e)[:256]
    return report


def compare_files(before,after,function="main",**kwargs):
    try:
        return compare(sentinel.read_bounded(Path(before),sentinel.MAX_IR,"before IR"),
                       sentinel.read_bounded(Path(after),sentinel.MAX_IR,"after IR"),function,**kwargs)
    except (sentinel.Unknown,OSError) as exc:
        return {"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","reason":str(exc)[:256]}


def main():
    if sys.argv[1:]==["--_solver-worker"]:
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_AS,(1024**3,1024**3))
            resource.setrlimit(resource.RLIMIT_CPU,(8,8))
            print(json.dumps(worker(sys.stdin.buffer.read(pin.MAX_WORKER_INPUT+1))))
            return 0
        except Exception: return 2
    p=argparse.ArgumentParser(description=SCOPE)
    p.add_argument("before",type=Path); p.add_argument("after",type=Path)
    p.add_argument("--function",default="main"); p.add_argument("--z3-library",type=Path,default=pin.DEFAULT_Z3)
    p.add_argument("--dur",type=Path); p.add_argument("--timeout-ms",type=int,default=2000)
    args=p.parse_args()
    report=compare_files(args.before,args.after,args.function,library=args.z3_library,dur=args.dur,timeout=args.timeout_ms)
    print(json.dumps(report,sort_keys=True))
    return {"SOLVER_UNSAT_EQUIVALENT":0,"CHECKED_COUNTEREXAMPLE":3}.get(report["status"],2)


if __name__=="__main__":
    sys.exit(main())
