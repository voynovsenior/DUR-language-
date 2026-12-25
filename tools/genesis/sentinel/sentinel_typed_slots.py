#!/usr/bin/env python3
"""Independent static IR8 typed stack/locals/call-tree resource envelope."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import sentinel
import verify_source
import verify_ir_equivalence as scalar
import verify_typed_i64_smt as bounded

PROFILE="dur3-shield-independent-ir8-logical-slots-v1"
SCOPE=("Selected bounded admitted pure canonical IR8 scalar function and reachable call tree. "
       "Logical scalar slots (arguments, initialized locals, operand stacks), not bytes, host RAM, "
       "borrow checking, OS isolation or native execution. Structural fuel conservative; path "
       "bound ignores condition feasibility and earlier arithmetic traps. No certificate.")
MAX_FUNCS=32;MAX_OPS=256;MAX_PARAMS=8;MAX_DEPTH=8;MAX_CALL_DEPTH=16;MAX_EXPANDED=4096
INDEX=re.compile(r"(arg|local|bind|call|brfalse) (0|[1-9][0-9]{0,2})")
NUM=re.compile(r"0|[1-9][0-9]{0,4}")
INT=re.compile(r"const (0|-?[1-9][0-9]{0,18})")
COMPARE={"eq","ne","lt","le","gt","ge"}
require=sentinel.require

def digest(data):return hashlib.sha256(data).hexdigest()

def parse(ir):
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    funcs=[];previous="";i=1
    while i<len(rows):
        f=rows[i].split(" ");i+=1
        require(5<=len(f)<=5+MAX_PARAMS and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(funcs)<MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(NUM.fullmatch(start) and NUM.fullmatch(end) and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span")
        previous=name;names=[];types=[]
        require(result in ("i64","bool"),"invalid result type")
        for p in params:
            pair=p.split(":")
            require(len(pair)==2 and pair[1] in ("i64","bool") and sentinel.ir5_name_ok(pair[0],False),"invalid argument")
            names.append(pair[0]);types.append(pair[1])
        require(len(set(names))==len(names),"duplicate parameter")
        require(name!="main" or (not types and result=="i64"),"invalid main signature")
        ops=[]
        while i<len(rows) and rows[i]!="end":
            require(len(ops)<MAX_OPS,"operation limit")
            op=rows[i];i+=1
            if (m:=INDEX.fullmatch(op)):ops.append((m[1],int(m[2])))
            elif (m:=INT.fullmatch(op)):
                n=int(m[1]);require(bounded.MIN<=n<=bounded.MAX,"constant outside i64");ops.append(("const",n))
            elif op in ("bool true","bool false"):ops.append(("bool",op=="bool true"))
            elif op in scalar.UNARY|scalar.BINARY|COMPARE|{"not","ret"}:ops.append((op,))
            else:raise sentinel.Unknown("unsupported instruction in logical slot model")
        require(i<len(rows) and ops,"unterminated or empty function");i+=1
        funcs.append((name,types,result,ops))
    require(any(f[0]=="main" for f in funcs),"missing main")
    return funcs

def calculate(ir,selected):
    funcs=parse(ir);ids={f[0]:i for i,f in enumerate(funcs)}
    require(isinstance(selected,str) and selected in ids,"unknown selected function")
    memo={};active=set()

    def plan(idx):
        if idx in memo:return memo[idx]
        require(idx not in active and len(active)<MAX_CALL_DEPTH,"recursive call or call-depth limit")
        active.add(idx)
        name,args,result,ops=funcs[idx]
        metric={"max_fuel":len(ops),"max_path_fuel":0,"max_call_depth":1,
                "max_frame_stack":0,"max_frame_locals":0,"max_live_scalar_slots":len(args)}
        def measure(stack,locals):
            metric["max_frame_stack"]=max(metric["max_frame_stack"],len(stack))
            metric["max_frame_locals"]=max(metric["max_frame_locals"],len(locals))
            metric["max_live_scalar_slots"]=max(metric["max_live_scalar_slots"],len(args)+len(stack)+len(locals))
        def walk(start,end,depth,locals):
            stack=[];locals=list(locals);fuel=0
            def pop(expected=None):
                require(bool(stack),"operand underflow");t=stack.pop()
                require(expected is None or t==expected,"operand type mismatch");return t
            measure(stack,locals)
            for pc in range(start,end):
                op,*values=ops[pc];fuel+=1
                if op=="arg":
                    n=values[0];require(n<len(args),"argument out of range");stack.append(args[n])
                elif op=="local":
                    n=values[0];require(n<len(locals),"uninitialized local");stack.append(locals[n])
                elif op=="bind":
                    require(depth==0 and values[0]==len(locals) and len(stack)==1,"invalid immutable root binding")
                    locals.append(pop())
                elif op=="const":stack.append("i64")
                elif op=="bool":stack.append("bool")
                elif op in scalar.UNARY:pop("i64");stack.append("i64")
                elif op in scalar.BINARY:pop("i64");pop("i64");stack.append("i64")
                elif op=="not":pop("bool");stack.append("bool")
                elif op in COMPARE:
                    t=pop();require(op in ("eq","ne") or t=="i64","ordered comparison needs i64")
                    pop(t);stack.append("bool")
                elif op=="call":
                    child_idx=values[0]
                    require(child_idx<len(funcs) and funcs[child_idx][0]!="main","invalid callee")
                    _,params,ret,_=funcs[child_idx]
                    for typ in reversed(params):pop(typ)
                    child=plan(child_idx)
                    metric["max_fuel"]+=child["max_fuel"];fuel+=child["max_path_fuel"]
                    require(metric["max_fuel"]<=MAX_EXPANDED,"expanded structural limit")
                    metric["max_call_depth"]=max(metric["max_call_depth"],1+child["max_call_depth"])
                    for k in ("max_frame_stack","max_frame_locals"):metric[k]=max(metric[k],child[k])
                    metric["max_live_scalar_slots"]=max(metric["max_live_scalar_slots"],len(args)+len(locals)+len(stack)+child["max_live_scalar_slots"])
                    stack.append(ret)
                elif op=="brfalse":
                    target=values[0]
                    require(depth<MAX_DEPTH and pc>start and pc+1<target<end and stack==["bool"],"invalid terminal branch")
                    # Each terminal arm starts with an empty operand stack and
                    # inherited immutable locals. Measure both syntactic arms.
                    return fuel+max(walk(pc+1,target,depth+1,locals),walk(target,end,depth+1,locals))
                elif op=="ret":
                    require(pc>start and pc+1==end and stack==[result],"invalid terminal return")
                    return fuel
                else:raise sentinel.Unknown("unsupported operation")
                measure(stack,locals)
            raise sentinel.Unknown("missing terminal return")
        metric["max_path_fuel"]=walk(0,len(ops),0,[])
        require(metric["max_call_depth"]<=MAX_CALL_DEPTH and metric["max_fuel"]<=MAX_EXPANDED
                and metric["max_path_fuel"]<=metric["max_fuel"],"resource model limit")
        active.remove(idx);memo[idx]=metric;return metric
    # Admit all functions, including unused helpers, but select bound only
    # from selected entry's transitive call graph.
    for i in range(len(funcs)):plan(i)
    return dict(memo[ids[selected]])

def strict_pairs(pairs):
    out={}
    for key,value in pairs:
        require(key not in out,"duplicate Shield receipt key");out[key]=value
    return out

def reject_constant(_):
    raise sentinel.Unknown("invalid Shield JSON constant")

def validate_receipt(raw,selected,budget,slot_budget,expected):
    require(isinstance(raw,dict),"invalid Shield receipt")
    keys={"profile","scope","function","effects","capabilities","budget","slot_budget",
          "max_fuel","max_call_depth","max_frame_stack","max_frame_locals","max_live_scalar_slots"}
    require(set(raw)==keys and raw["profile"]=="genesis-typed-shield-v1" and raw["scope"]=="admitted pure typed scalar IR; not OS isolation"
            and raw["function"]==selected and raw["effects"]==[] and raw["capabilities"]==[],"invalid Shield receipt scope")
    for k in ("max_fuel","max_call_depth","max_frame_stack","max_frame_locals","max_live_scalar_slots"):
        require(type(raw[k]) is int and raw[k]==expected[k],"Shield receipt differs at "+k)
    require(type(raw["budget"]) is int and raw["budget"]==budget and type(raw["slot_budget"]) is int and raw["slot_budget"]==slot_budget,"receipt budget mismatch")
    require(expected["max_fuel"]<=budget and expected["max_live_scalar_slots"]<=slot_budget,"budget exceeded")

def inspect(ir,selected="main",*,compiler=None,compiler_sha256=None,budget=4096,slot_budget=4096):
    out={"profile":PROFILE,"scope":SCOPE,"function":selected,"status":"UNKNOWN","certified":False}
    try:
        if isinstance(ir,bytes):out["ir_sha256"]=digest(ir)
        try:
            expected=calculate(ir,selected)
        except (sentinel.Unknown,UnicodeError) as err:
            out.update(status="UNSUPPORTED",reason=str(err)[:256]);return out
        out.update(ir_sha256=digest(ir),independent_model=expected)
        require(type(budget) is int and 1<=budget<=65536 and type(slot_budget) is int and 1<=slot_budget<=65536,"invalid budget")
        require(compiler is not None and isinstance(compiler_sha256,str) and re.fullmatch(r"[0-9a-f]{64}",compiler_sha256),"explicit trusted compiler pin required")
        p=Path(compiler);require(os.access(p,os.X_OK),"compiler unavailable")
        blob=sentinel.read_bounded(p,verify_source.COMPILER_LIMIT,"trusted compiler")
        out["compiler_sha256"]=digest(blob);require(out["compiler_sha256"]==compiler_sha256,"compiler pin mismatch")
        with tempfile.TemporaryDirectory(prefix="dur-slot-proof-") as td:
            root=Path(td);exe=root/"trusted";exe.write_bytes(blob);exe.chmod(0o500)
            inp=root/"input.durir";inp.write_bytes(ir);inp.chmod(0o400)
            env={"PATH":os.defpath,"HOME":td,"TMPDIR":td,"LANG":"C","LC_ALL":"C","TZ":"UTC"}
            status,data=bounded.bounded_run([str(exe),"typed","shield",str(inp),"--function",selected,"--budget",str(budget),"--slot-budget",str(slot_budget)],10,cwd=root,env=env)
        fuel=expected["max_fuel"];slots=expected["max_live_scalar_slots"]
        if fuel>budget or slots>slot_budget:
            text=f"DUR Genesis: Shield: static fuel bound {fuel} exceeds budget {budget}\n" if fuel>budget else f"DUR Genesis: Shield: static live scalar slot bound {slots} exceeds budget {slot_budget}\n"
            if status==1 and data==text.encode("ascii"):
                out.update(status="FAILED",kind="independently-confirmed-static-budget-refusal",diagnostic=text.strip())
            else:out.update(status="UNKNOWN",reason="Expected precise budget refusal did not replay")
            return out
        require(status==0,"trusted Shield refused independent admitted envelope")
        receipt=json.loads(data,object_pairs_hook=strict_pairs,parse_constant=reject_constant)
        validate_receipt(receipt,selected,budget,slot_budget,expected)
        out.update(status="VERIFIED",kind="independent-logical-resource-envelope",receipt=receipt)
    except (sentinel.Unknown,OSError,UnicodeError,TypeError,ValueError,KeyError,subprocess.SubprocessError) as err:
        out["reason"]=str(err)[:256]
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("ir",type=Path);p.add_argument("--function",default="main");p.add_argument("--compiler",type=Path);p.add_argument("--compiler-sha256");p.add_argument("--budget",type=int,default=4096);p.add_argument("--slot-budget",type=int,default=4096)
    a=p.parse_args()
    try:out=inspect(sentinel.read_bounded(a.ir,sentinel.MAX_IR,"IR"),a.function,compiler=a.compiler,compiler_sha256=a.compiler_sha256,budget=a.budget,slot_budget=a.slot_budget)
    except (sentinel.Unknown,OSError) as err:out={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","reason":str(err),"certified":False}
    print(json.dumps(out,sort_keys=True));sys.exit({"VERIFIED":0,"FAILED":3}.get(out["status"],2))
