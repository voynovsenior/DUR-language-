#!/usr/bin/env python3
"""L4 composition: eliminate total immutable root bindings, then use terminal-tree SMT."""
import argparse
import json
from pathlib import Path
import re
import sys
import verify_typed_scalar_tree_smt as tree

require = tree.require
PROFILE = "dur3-l4-ir8-scalar-total-local-terminal-tree-qfbv-z3-v1"
SCOPE = ("Pure selected i64/Bool IR8 terminal tree, at most eight immutable eager root bindings "
         "with total initializers. Return value or first arithmetic trap only. No source, native, "
         "fuel, trace, memory, or whole-program claim; trusted normalization plus pinned solver, not a certificate.")
SLOT = re.compile(r"(bind|local) (0|[1-7])")
TOTAL_UNARY = {"bitnot": "i64", "not": "bool"}
TOTAL_BINARY = {"bitand", "bitor", "bitxor"}
MAX_EXPANDED = tree.pin.MAX_OPS


def expand(ir, name):
    """Expand only complete, pure, total root expressions. Each substitution is bounded."""
    require(isinstance(ir, bytes) and 0 < len(ir) <= tree.sentinel.MAX_IR and ir.endswith(b"\n"), "invalid input wire")
    require(isinstance(name, str) and tree.sentinel.ir5_name_ok(name, True), "invalid selected function")
    rows = ir[:-1].decode("ascii").split("\n")
    starts = [i for i, line in enumerate(rows) if line.startswith("fn " + name + " ")]
    require(len(starts) == 1, "selected declaration count")
    start = starts[0]
    require("end" in rows[start+1:], "missing end")
    end = rows.index("end", start+1)
    ops = rows[start+1:end]
    require(0 < len(ops) <= tree.pin.MAX_OPS, "original function instruction bound")
    bind_positions = [i for i, op in enumerate(ops) if op.startswith("bind ")]
    if not bind_positions:
        tree.parse(ir, name)
        return ir, 0
    fields = rows[start].split(" ")
    require(5 <= len(fields) <= 5+tree.pin.MAX_ARGS, "header size")
    args = [p.split(":") for p in fields[5:]]
    require(all(len(p)==2 and p[1] in ("i64","bool") for p in args), "argument type")
    types = [p[1] for p in args]
    bound = []
    stack = []
    prefix = bind_positions[-1] + 1
    for op in ops[:prefix]:
        slot = SLOT.fullmatch(op)
        if slot:
            mode, idx = slot[1], int(slot[2])
            if mode == "bind":
                require(len(stack)==1 and idx==len(bound), "invalid eager immutable root binding")
                bound.append(stack.pop())
            else:
                require(idx < len(bound), "read before binding")
                stack.append(bound[idx])
            continue
        if (m := tree.scalar.ARG.fullmatch(op)):
            idx = int(m[1]); require(idx < len(types), "invalid initializer argument")
            t, expr = types[idx], (op,)
        elif (m := tree.scalar.INT.fullmatch(op)):
            require(tree.pin.MIN <= int(m[1]) <= tree.pin.MAX, "invalid initializer literal")
            t, expr = "i64", (op,)
        elif op in ("bool true","bool false"):
            t, expr = "bool", (op,)
        elif op in TOTAL_UNARY:
            require(stack and stack[-1][0]==TOTAL_UNARY[op], "initializer unary type")
            t, a = stack.pop(); expr = a + (op,)
        elif op in TOTAL_BINARY | tree.COMPARE:
            require(len(stack)>=2, "initializer binary arity")
            t,b = stack.pop(); u,a = stack.pop()
            require(t==u and (t=="i64" or op in ("eq","ne")), "initializer binary type")
            expr = a+b+(op,); t = "bool" if op in tree.COMPARE else "i64"
        else:
            raise tree.sentinel.Unknown("initializer not a total expression under this profile")
        require(len(expr)<=MAX_EXPANDED, "initializer expansion bound")
        stack.append((t,expr))
    require(not stack and 1 <= len(bound) <= 8, "invalid binding prefix")
    indices = {}; tail = []; branches = []
    for pc in range(prefix,len(ops)):
        indices[pc]=len(tail)
        op = ops[pc]
        if (m := SLOT.fullmatch(op)) and m[1]=="local":
            idx=int(m[2]); require(idx<len(bound),"unbound local in tree"); tail.extend(bound[idx][1])
        else:
            if (m := tree.BRANCH.fullmatch(op)):
                branches.append((len(tail),int(m[1])))
            tail.append(op)
        require(len(tail)<=MAX_EXPANDED,"terminal tree expansion bound")
    for pc,dst in branches:
        require(dst in indices, "branch outside retained tail")
        tail[pc]="brfalse "+str(indices[dst])
    rewritten=("\n".join(rows[:start+1]+tail+rows[end:])+"\n").encode("ascii")
    tree.parse(rewritten,name)
    return rewritten,len(bound)


def compare(before,after,function="main",*,library=tree.pin.DEFAULT_Z3,dur=None,timeout=2000):
    out={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN"}
    try:
        a,ba=expand(before,function); b,bb=expand(after,function)
        require(ba+bb>0,"at least one root binding required")
        fallback=tree.compare(a,b,function,library=library,dur=dur,timeout=timeout)
        out.update(before_ir_sha256=tree.pin.digest(before),after_ir_sha256=tree.pin.digest(after),
                   normalized_before_sha256=tree.pin.digest(a),normalized_after_sha256=tree.pin.digest(b),
                   bindings=[ba,bb],function=function)
        for k in ("z3_sha256","z3_version","query_sha256"):
            if k in fallback: out[k]=fallback[k]
        if fallback["status"]=="SOLVER_UNSAT_EQUIVALENT":
            out.update(status=fallback["status"],kind="trusted-total-binding-elimination-plus-solver-relative-unsat-no-certificate")
        elif fallback["status"]=="CHECKED_COUNTEREXAMPLE":
            types,result,_=tree.parse(a,function)
            args=[v if t=="bool" else int(v) for t,v in zip(types,fallback["args"])]
            blob=tree.sentinel.read_bounded(Path(dur),tree.verify_source.COMPILER_LIMIT,"trusted VM")
            require(tree.pin.digest(blob)==fallback["vm_sha256"],"VM changed between normalized and original replay")
            for ir,witness in ((before,fallback["before"]),(after,fallback["after"])):
                require(list(tree.vm_outcome(blob,ir,function,args,result))==witness,"original VM disagrees with normalized witness")
            for k in ("status","args","before","after","vm_sha256"): out[k]=fallback[k]
        else:
            out["reason"]=fallback.get("reason","inner profile refused")
    except (tree.sentinel.Unknown, ValueError, UnicodeError, OSError, TypeError, KeyError, tree.pin.subprocess.SubprocessError) as err:
        out["reason"]=str(err)[:256]
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE)
    p.add_argument("before",type=Path); p.add_argument("after",type=Path)
    p.add_argument("--function",default="main"); p.add_argument("--dur",type=Path)
    p.add_argument("--z3-library",type=Path,default=tree.pin.DEFAULT_Z3); p.add_argument("--timeout-ms",type=int,default=2000)
    a=p.parse_args()
    try:
        report=compare(tree.sentinel.read_bounded(a.before,tree.sentinel.MAX_IR,"before"),
            tree.sentinel.read_bounded(a.after,tree.sentinel.MAX_IR,"after"),a.function,dur=a.dur,library=a.z3_library,timeout=a.timeout_ms)
    except (tree.sentinel.Unknown,OSError) as exc: report={"profile":PROFILE,"scope":SCOPE,"status":"UNKNOWN","reason":str(exc)[:256]}
    print(json.dumps(report,sort_keys=True));sys.exit({"SOLVER_UNSAT_EQUIVALENT":0,"CHECKED_COUNTEREXAMPLE":3}.get(report["status"],2))
