#!/usr/bin/env python3
"""Independent bounded L4 equivalence check for pure ordered scalar IR leaves."""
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
import verify_source

PROFILE="dur3-l4-neutral-identities-v1"
SCOPE=("Selected pure straight-line signed i64 IR expression: same returned value or "
       "same first arithmetic trap category for every positional input; not native code, "
       "source lowering or whole-program certification; fuel, trace and trap/source offsets excluded")
TYPED_PROFILE="dur3-l4-ir8-neutral-identities-v2"
TYPED_SCOPE=("Selected canonical IR8 pure straight-line signed i64 expression; same returned "
             "value or first arithmetic trap category for every i64 positional input. "
             "No Bool, calls, locals, branches, source lowering, ABI, machine code, "
             "fuel/trace or whole-program proof.")
CONSTANT_PROFILE="dur3-l4-ir8-checked-constants-v3"
CONSTANT_SCOPE=(TYPED_SCOPE + " Neutral identities and independently evaluated total closed constant subtrees; "
                "potentially trapping constant expressions are retained in order.")
I64_MIN=-(1<<63)
I64_MAX=(1<<63)-1
MAX_OPS=4096
MAX_PARAMS=16
SPAN=re.compile(r"0|[1-9][0-9]{0,4}")
INT=re.compile(r"const (0|-?[1-9][0-9]{0,18})")
ARG=re.compile(r"arg (0|[1-9][0-9]?)")
UNARY={"neg","bitnot"}
BINARY={"add","sub","mul","div","rem","bitand","bitor","bitxor","shl","shr"}
require=sentinel.require


def digest(b):
    return hashlib.sha256(b).hexdigest()


def parse(ir,function):
    """Independently admit only an expression module, not a general IR program."""
    require(0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR size or terminator")
    require(isinstance(function,str) and sentinel.ir5_name_ok(function,True),"invalid selected function name")
    lines=ir[:-1].decode("ascii").split("\n")
    typed=lines[0]=="DURIR 8 i64-bool-checked"
    h=re.fullmatch(r"DURIR ([1-7]) i64-checked",lines[0])
    require(typed or h,"unsupported canonical IR header")
    version=8 if typed else int(h[1])
    i,previous,highest=1,"",1
    functions={}
    while i<len(lines):
        fields=lines[i].split(" "); i+=1
        offset=5 if typed else 4
        require(offset<=len(fields)<=offset+MAX_PARAMS and fields[0]=="fn","invalid function header")
        name,params=fields[1],fields[offset:]
        if typed:
            require(fields[4]=="i64","typed neutral proof requires signed i64 return")
            require(all(p.endswith(":i64") and p.count(":")==1 for p in params),
                    "typed neutral proof requires signed i64 parameters")
            params=[p[:-4] for p in params]
        require(len(functions)<2 and name>previous and sentinel.ir5_name_ok(name,True)
                and len(params)==len(set(params)) and all(sentinel.ir5_name_ok(p,False) for p in params),
                "invalid or unsupported function/parameter inventory")
        require(name!="main" or not params,"main must be nullary")
        require(SPAN.fullmatch(fields[2]) and SPAN.fullmatch(fields[3]),"invalid canonical source span")
        start,end=int(fields[2]),int(fields[3])
        require(0<=start<end<=sentinel.MAX_SOURCE,"source span outside bound")
        previous=name
        ops=[]
        depth=0
        saw_ret=False
        while i<len(lines) and lines[i]!="end":
            row=lines[i]; i+=1
            require(len(ops)<MAX_OPS,"L4 expression operation limit")
            if typed and row=="ret":
                require(depth==1 and ops and i<len(lines) and lines[i]=="end",
                        "typed neutral proof requires a single terminal ret")
                saw_ret=True
                break
            require(not typed or len(ops)<MAX_OPS-1,"L4 IR8 terminal return exceeds operation limit")
            if row in UNARY|BINARY:
                n=1 if row in UNARY else 2
                require(depth>=n,"expression operand underflow")
                depth=depth-n+1
                ops.append((row,))
                if row in ("shl","shr"):
                    highest=max(highest,7)
                elif row in ("bitand","bitor","bitxor","bitnot"):
                    highest=max(highest,6)
                elif row in ("div","rem"):
                    highest=max(highest,5)
            else:
                m=ARG.fullmatch(row)
                if m:
                    value=int(m[1])
                    require(value<len(params),"argument outside signature")
                    ops.append(("arg",value))
                else:
                    m=INT.fullmatch(row)
                    require(m,"L4 unsupported instruction (no branches, calls or locals)")
                    value=int(m[1])
                    require(-(1<<63)<=value<(1<<63),"integer operand outside signed i64")
                    ops.append(("const",value))
                depth+=1
        require(i<len(lines) and depth==1 and ops and (not typed or saw_ret),"unterminated or invalid expression")
        i+=1
        functions[name]=(len(params),ops)
    if function=="main":
        require(set(functions)=={"main"},"L4 selected main requires a single-function module")
    else:
        require(set(functions)=={"main",function} and functions["main"]==(0,[("const",0)]),
                "L4 named leaf requires only that leaf and a trivial nullary main")
    require(typed or version==highest,"noncanonical IR feature header for selected expression")
    return version,functions[function]


def checked_constant(op,left,right=None):
    """Return exact i64 value only if a closed operation is total.

    Python integers are unbounded; division is explicitly truncating
    toward zero and left shifts use mathematical multiplication. No
    float conversion, saturation or wrapping of checked operations.
    A None result means retain the original operation and its fault order.
    """
    if op=="neg":
        result=-left
    elif op=="bitnot":
        result=~left
    elif op=="add":
        result=left+right
    elif op=="sub":
        result=left-right
    elif op=="mul":
        result=left*right
    elif op in ("div","rem"):
        if right==0 or (left==I64_MIN and right==-1):
            return None
        quotient=abs(left)//abs(right)
        if (left<0)!=(right<0):
            quotient=-quotient
        result=quotient if op=="div" else left-quotient*right
    elif op=="bitand":
        result=left&right
    elif op=="bitor":
        result=left|right
    elif op=="bitxor":
        result=left^right
    elif op in ("shl","shr"):
        if not 0<=right<=63:
            return None
        result=left*(1<<right) if op=="shl" else left>>right
    else:
        raise sentinel.Unknown("unsupported constant operation")
    return result if I64_MIN<=result<=I64_MAX else None


class Arena:
    """Ordered expression interning, not common-subexpression elimination.

    Node IDs compare full ordered structure. Repeated edges remain repeated
    evaluations in the semantic expression. No evaluation or trap is hidden
    by interning. Iterative parsing/serialization avoids Python recursion.
    """
    def __init__(self):
        self.nodes=[]
        self.ids={}
    def intern(self,node):
        old=self.ids.get(node)
        if old is not None:
            return old
        i=len(self.nodes)
        self.ids[node]=i
        self.nodes.append(node)
        return i
    def literal(self,node,value):
        return self.nodes[node]==("const",value)
    def normalize(self,ops,checked_constants=False):
        stack=[]
        rewrites=Counter()
        for row in ops:
            op=row[0]
            if op in ("arg","const"):
                stack.append(self.intern(row))
                continue
            if op in UNARY:
                a=stack.pop()
                node=self.nodes[a]
                value=checked_constant(op,node[1]) if checked_constants and node[0]=="const" else None
                if value is not None:
                    rewrites["fold-"+op]+=1
                    stack.append(self.intern(("const",value)))
                else:
                    stack.append(self.intern((op,a)))
                continue
            b,a=stack.pop(),stack.pop()
            if checked_constants and self.nodes[a][0]==self.nodes[b][0]=="const":
                value=checked_constant(op,self.nodes[a][1],self.nodes[b][1])
                if value is not None:
                    rewrites["fold-"+op]+=1
                    stack.append(self.intern(("const",value)))
                    continue
            # Each selected rule discards only a proven literal and a total
            # identity operation. Never drop or duplicate the other operand.
            replacement=None
            rule=None
            if op in ("add","bitor","bitxor") and self.literal(b,0):
                replacement,rule=a,op+"-right-zero"
            elif op in ("add","bitor","bitxor") and self.literal(a,0):
                replacement,rule=b,op+"-left-zero"
            elif op=="sub" and self.literal(b,0):
                replacement,rule=a,"sub-right-zero"
            elif op=="mul" and self.literal(b,1):
                replacement,rule=a,"mul-right-one"
            elif op=="mul" and self.literal(a,1):
                replacement,rule=b,"mul-left-one"
            elif op=="div" and self.literal(b,1):
                replacement,rule=a,"div-right-one"
            elif op=="bitand" and self.literal(b,-1):
                replacement,rule=a,"bitand-right-all-ones"
            elif op=="bitand" and self.literal(a,-1):
                replacement,rule=b,"bitand-left-all-ones"
            elif op in ("shl","shr") and self.literal(b,0):
                replacement,rule=a,op+"-right-zero"
            if replacement is not None:
                rewrites[rule]+=1
                stack.append(replacement)
            else:
                stack.append(self.intern((op,a,b)))
        require(len(stack)==1,"invalid normalized stack")
        return stack[0],dict(sorted(rewrites.items()))

    def wire(self,root):
        # Serialize expanded postfix in ordered form. Each original input
        # has <=MAX_OPS and rewrites only reduce expression size.
        pending=[(root,False)]
        rows=[]
        while pending:
            node_id,after=pending.pop()
            node=self.nodes[node_id]
            op=node[0]
            if op in ("const","arg"):
                rows.append(f"{op} {node[1]}")
            elif after:
                rows.append(op)
            else:
                pending.append((node_id,True))
                pending.extend((child,False) for child in reversed(node[1:]))
            require(len(rows)<=MAX_OPS,"normal form operation limit")
        return ("\n".join(rows)+"\n").encode("ascii")


def result_base(function):
    return {"profile":PROFILE,"scope":SCOPE,"function":function,"status":"UNKNOWN"}


def compare(before,after,function,*,checked_constants=False):
    r=result_base(function)
    try:
        require(len(before)<=sentinel.MAX_IR and len(after)<=sentinel.MAX_IR,"IR exceeds size limit")
        r.update(before_ir_sha256=digest(before),after_ir_sha256=digest(after))
        left_version,(left_arity,left)=parse(before,function)
        right_version,(right_arity,right)=parse(after,function)
        require((left_version==8)==(right_version==8),"typed and legacy proof domains are separate")
        require(left_arity==right_arity,"different positional input arity")
        if checked_constants:
            require(left_version==8 and right_version==8,"checked constant profile requires canonical typed IR8")
            r.update(profile=CONSTANT_PROFILE,scope=CONSTANT_SCOPE)
        elif left_version==8:
            r.update(profile=TYPED_PROFILE,scope=TYPED_SCOPE)
        arena=Arena()
        lhs,left_rewrites=arena.normalize(left,checked_constants)
        rhs,right_rewrites=arena.normalize(right,checked_constants)
        r.update(arity=left_arity,before_ir_version=left_version,after_ir_version=right_version,
                 before_operations=len(left),after_operations=len(right),
                 before_rewrites=left_rewrites,after_rewrites=right_rewrites)
        # Equality is exact structural identity in the shared interning arena,
        # not hash equality and not empirical differential testing.
        require(lhs==rhs,"different ordered normal forms; equivalence not established")
        normal=arena.wire(lhs)
        r.update(status="VERIFIED_EQUIVALENT",proof_kind="ordered-checked-constants-and-identities" if checked_constants else "ordered-neutral-identities",
                 normal_form_sha256=digest(normal),normal_form_operations=normal.count(b"\n"))
    except (ValueError,TypeError) as error:
        r["reason"]=str(error)
    return r


def compare_files(before_path,after_path,function,dur=None,before_source=None,after_source=None,*,checked_constants=False):
    r=result_base(function)
    try:
        before=sentinel.read_bounded(before_path,sentinel.MAX_IR,"before IR")
        after=sentinel.read_bounded(after_path,sentinel.MAX_IR,"after IR")
        r.update(before_ir_sha256=digest(before),after_ir_sha256=digest(after))
        args=(dur,before_source,after_source)
        require(all(a is None for a in args) or all(a is not None for a in args),
                "source replay requires --dur and both source files")
        if dur is not None:
            # One immutable compiler snapshot, two independent bounded source
            # snapshots. A mismatch prevents any positive IR proof in this run.
            binary_path=Path(dur).absolute()
            require(os.access(binary_path,os.X_OK),"compiler path is not executable")
            binary=sentinel.read_bounded(binary_path,verify_source.COMPILER_LIMIT,"compiler")
            left_source=sentinel.read_bounded(before_source,sentinel.MAX_SOURCE,"before source")
            right_source=sentinel.read_bounded(after_source,sentinel.MAX_SOURCE,"after source")
            r.update(compiler_sha256=digest(binary),before_source_sha256=digest(left_source),
                     after_source_sha256=digest(right_source),source_replay_match=False,
                     source_replay_scope="exact canonical lowering by supplied trusted compiler snapshot; not independent frontend proof")
            typed_before=before.startswith(b"DURIR 8 i64-bool-checked\n")
            typed_after=after.startswith(b"DURIR 8 i64-bool-checked\n")
            require(typed_before==typed_after,"typed and legacy proof domains are separate")
            if typed_before:
                lrep=verify_source.lower_snapshot(binary,left_source,typed=True)
                rrep=verify_source.lower_snapshot(binary,right_source,typed=True)
            else:
                lrep=verify_source.lower_snapshot(binary,left_source)
                rrep=verify_source.lower_snapshot(binary,right_source)
            r.update(reproduced_before_ir_sha256=digest(lrep),reproduced_after_ir_sha256=digest(rrep))
            require(lrep==before and rrep==after,"source replay did not exactly reproduce both supplied IR inputs")
            r["source_replay_match"]=True
        else:
            r["source_replay_scope"]="not requested; only independent IR expression comparison"
        r.update(compare(before,after,function,checked_constants=checked_constants))
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        r["reason"]=str(error)
    return r


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("before",type=Path)
    p.add_argument("after",type=Path)
    p.add_argument("function")
    p.add_argument("--dur",type=Path,help="trusted local compiler for optional exact source replay")
    p.add_argument("--before-source",type=Path)
    p.add_argument("--after-source",type=Path)
    p.add_argument("--checked-constants",action="store_true",help="opt into IR8 closed total constant proof profile v3")
    a=p.parse_args()
    result=compare_files(a.before,a.after,a.function,a.dur,a.before_source,a.after_source,checked_constants=a.checked_constants)
    print(json.dumps(result,sort_keys=True))
    sys.exit(0 if result["status"]=="VERIFIED_EQUIVALENT" else 2)
