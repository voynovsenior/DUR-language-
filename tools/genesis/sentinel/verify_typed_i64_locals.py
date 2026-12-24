#!/usr/bin/env python3
"""Independent bounded IR8 ordered immutable-local i64 equivalence proof."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import sentinel
import verify_ir_equivalence as scalar
import verify_source

PROFILE = "dur3-l4-ir8-i64-linear-locals-v1"
SCOPE = ("Selected straight-line IR8 i64 function, 1..128 immutable sequential local bindings, "
         "prior-only local reads, one terminal return; exact ordered normalized binding "
         "expressions and return result, same first arithmetic fault category or returned "
         "i64 for every positional input. No Bool, call, branch, substitution, inlining, "
         "dead-binding deletion, machine/ABI, source correctness, fuel/trace/offset "
         "equivalence or whole-program certification.")
MAX_LOCALS = 128
MAX_PARAMS = 16
MAX_OPS = scalar.MAX_OPS
LOCAL = re.compile(r"(bind|local) (0|[1-9][0-9]{0,2})")
require = sentinel.require


def digest(value):
    return hashlib.sha256(value).hexdigest()


def parse(ir, selected):
    """Split independently validated eager stack into binding expressions + return."""
    require(isinstance(ir, bytes) and 0 < len(ir) <= sentinel.MAX_IR and ir.endswith(b"\n"),
            "invalid IR length or final LF")
    require(sentinel.ir5_name_ok(selected, True), "invalid selected function name")
    lines=ir[:-1].decode("ascii").split("\n")
    require(lines[0] == "DURIR 8 i64-bool-checked", "requires exact typed IR8 header")
    i, last = 1, ""
    entries = {}
    while i < len(lines):
        fields=lines[i].split(" ");i+=1
        require(5<=len(fields)<=5+MAX_PARAMS and fields[0]=="fn", "invalid typed function signature")
        _,name,start,end,result,*params=fields
        require(len(entries)<2 and name>last and sentinel.ir5_name_ok(name,True), "invalid function inventory")
        last=name
        require(result=="i64" and scalar.SPAN.fullmatch(start) and scalar.SPAN.fullmatch(end)
                and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE, "requires canonical signed i64 result and span")
        names=[]
        for param in params:
            pair=param.split(":")
            require(len(pair)==2 and pair[1]=="i64" and sentinel.ir5_name_ok(pair[0],False), "requires exact i64 parameter")
            names.append(pair[0])
        require(len(names)==len(set(names)) and (name!="main" or not names), "duplicate or invalid parameter")
        binds=[];expression=[];depth=0;count=0;ret=None
        while i<len(lines) and lines[i]!="end":
            row=lines[i];i+=1;count+=1
            require(count<=MAX_OPS, "linear local operation limit")
            if row=="ret":
                require(depth==1 and expression and i<len(lines) and lines[i]=="end", "single expression terminal ret required")
                ret=expression
                break
            local=LOCAL.fullmatch(row)
            if local and local[1]=="bind":
                k=int(local[2])
                require(k==len(binds)<MAX_LOCALS and depth==1 and expression,
                        "binding must be sequential, immutable and consume one complete expression")
                binds.append(expression);expression=[];depth=0
                continue
            if local and local[1]=="local":
                k=int(local[2])
                require(k<len(binds), "local read before immutable binding")
                expression.append(("local",k));depth+=1
            elif row in scalar.UNARY|scalar.BINARY:
                n=1 if row in scalar.UNARY else 2
                require(depth>=n,"expression operand underflow")
                expression.append((row,));depth=depth-n+1
            else:
                m=scalar.ARG.fullmatch(row)
                if m:
                    k=int(m[1]);require(k<len(names), "argument outside signature")
                    expression.append(("arg",k))
                else:
                    m=scalar.INT.fullmatch(row)
                    require(m,"unsupported instruction (only i64 expression, bind/local and ret)")
                    value=int(m[1]);require(scalar.I64_MIN<=value<=scalar.I64_MAX, "literal outside i64")
                    expression.append(("const",value))
                depth+=1
        require(ret is not None and i<len(lines) and lines[i]=="end", "unterminated function or no terminal ret")
        i+=1
        entries[name]=(len(params),binds,ret,count)
    if selected=="main":
        require(set(entries)=={"main"}, "selected main requires single-function module")
    else:
        require(set(entries)=={"main",selected} and entries["main"]==(0,[],[("const",0)],2),
                "named leaf requires only selected function and trivial zero main")
    require(1<=len(entries[selected][1])<=MAX_LOCALS, "selected function has no immutable locals")
    return entries[selected]


def normalize(arena, binds, ret):
    """Use existing independent i64 identity/fold rules, with disjoint local leaves.

    Parameters are 0..15. Virtual IDs 16..143 are immutable already-computed
    locals, not substitutions for their defining expressions. Every binding
    remains a separate ordered expression evaluated exactly once. Interning
    is only structural equality, never runtime common-subexpression reuse.
    """
    roots=[];rewrites=Counter()
    for expression in [*binds,ret]:
        virtual=[("arg",MAX_PARAMS+row[1]) if row[0]=="local" else row for row in expression]
        root,counts=arena.normalize(virtual,checked_constants=True)
        roots.append(root);rewrites.update(counts)
    return tuple(roots),dict(sorted(rewrites.items()))


def normal_wire(arena, roots):
    """Canonical proof serialization only, not a new DURIR format."""
    rows=["DUR-L4-I64-LINEAR-LOCALS 1"]
    for index,root in enumerate(roots):
        for row in arena.wire(root).decode("ascii").splitlines():
            if row.startswith("arg ") and int(row[4:])>=MAX_PARAMS:
                row="local "+str(int(row[4:])-MAX_PARAMS)
            rows.append(row)
        rows.append("ret" if index+1==len(roots) else f"bind {index}")
    require(len(rows)<=MAX_OPS+1,"normal form operation limit")
    return ("\n".join(rows)+"\n").encode("ascii")


def base(function):
    return {"profile":PROFILE,"scope":SCOPE,"function":function,"status":"UNKNOWN"}


def compare(before,after,function):
    r=base(function)
    try:
        require(len(before)<=sentinel.MAX_IR and len(after)<=sentinel.MAX_IR,"IR exceeds size limit")
        r.update(before_ir_sha256=digest(before),after_ir_sha256=digest(after))
        la,lb,lr,lo=parse(before,function);ra,rb,rr,ro=parse(after,function)
        require(la==ra,"different positional input arity")
        require(len(lb)==len(rb),"different immutable binding inventory; no deletion or duplication admitted")
        arena=scalar.Arena()
        lhs,lcounts=normalize(arena,lb,lr);rhs,rcounts=normalize(arena,rb,rr)
        r.update(arity=la,bindings=len(lb),before_operations=lo,after_operations=ro,
                 before_rewrites=lcounts,after_rewrites=rcounts)
        # Compare ordered tuple of interned exact structural expression IDs;
        # no hashes used to establish equality. If a binding or final return
        # differs, even a dead one, fail closed with the first differing slot.
        for index,(left,right) in enumerate(zip(lhs,rhs)):
            require(left==right,"different ordered normalized binding " + str(index)
                    if index<len(lb) else "different ordered normalized return")
        wire=normal_wire(arena,lhs)
        r.update(status="VERIFIED_EQUIVALENT",proof_kind="ordered-i64-local-bindings-and-return",
                 normal_form_sha256=digest(wire),normal_form_operations=wire.count(b"\n")-1)
    except (ValueError,TypeError) as error:
        r["reason"]=str(error)
    return r


def compare_files(before_path,after_path,function,dur=None,before_source=None,after_source=None):
    r=base(function)
    try:
        before=sentinel.read_bounded(before_path,sentinel.MAX_IR,"before IR")
        after=sentinel.read_bounded(after_path,sentinel.MAX_IR,"after IR")
        r.update(before_ir_sha256=digest(before),after_ir_sha256=digest(after))
        args=(dur,before_source,after_source)
        require(all(a is None for a in args) or all(a is not None for a in args),"source replay requires --dur and both source files")
        if dur is not None:
            r.update(source_replay_match=False,
                     source_replay_scope="exact canonical typed lowering by supplied trusted compiler snapshot; not independent frontend proof")
            require(os.access(dur,os.X_OK),"trusted compiler path is not executable")
            binary=sentinel.read_bounded(dur,verify_source.COMPILER_LIMIT,"compiler")
            left=sentinel.read_bounded(before_source,sentinel.MAX_SOURCE,"before source")
            right=sentinel.read_bounded(after_source,sentinel.MAX_SOURCE,"after source")
            r.update(compiler_sha256=digest(binary),before_source_sha256=digest(left),after_source_sha256=digest(right))
            lrep=verify_source.lower_snapshot(binary,left,typed=True);rrep=verify_source.lower_snapshot(binary,right,typed=True)
            r.update(reproduced_before_ir_sha256=digest(lrep),reproduced_after_ir_sha256=digest(rrep))
            require(lrep==before and rrep==after,"source replay did not exactly reproduce both supplied typed IR inputs")
            r["source_replay_match"]=True
        else:
            r["source_replay_scope"]="not requested; only independent IR comparison"
        r.update(compare(before,after,function))
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        r["reason"]=str(error)
    return r


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("before",type=Path);p.add_argument("after",type=Path);p.add_argument("function")
    p.add_argument("--dur",type=Path,help="explicitly trusted local compiler snapshot")
    p.add_argument("--before-source",type=Path);p.add_argument("--after-source",type=Path)
    a=p.parse_args()
    result=compare_files(a.before,a.after,a.function,a.dur,a.before_source,a.after_source)
    print(json.dumps(result,sort_keys=True));sys.exit(0 if result["status"]=="VERIFIED_EQUIVALENT" else 2)
