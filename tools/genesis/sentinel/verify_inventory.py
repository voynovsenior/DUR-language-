#!/usr/bin/env python3
"""Replay canonical IR1–7 once and inventory each declared bounded ARM64 leaf."""
import argparse
import json
from pathlib import Path
import re
import struct
import sys

import sentinel
import verify_source

REPORT_PROFILE="dur3-leaf-inventory-v1"
SCOPE=("each declared canonical IR1-7 function's independent bounded ARM64 object leaf admission; "
       "additional symbols, linkage, execution, interactions and whole-program safety excluded")
MAX_FUNCTIONS=128
MAX_PARAMS=16
MAX_OPS=4096
NAME=re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}")
DECIMAL=re.compile(r"0|[1-9][0-9]{0,4}")
INT64=re.compile(r"const (0|-?[1-9][0-9]{0,18})")
INDEX=re.compile(r"(arg|bind|local|call|brfalse) (0|[1-9][0-9]{0,4})")
SIMPLE={"add","sub","mul","div","rem","bitand","bitor","bitxor","bitnot",
        "shl","shr","neg","eq","ne","lt","le","gt","ge","ret"}


def names(ir,source_size=None):
    """Bound and validate inventory syntax before producing any leaf report.

    The trusted compiler replay establishes canonical source admission; this
    parser is a separate structural listing, not a second frontend/type checker.
    Unknown or malformed rows cannot be hidden as body text or a new header.
    """
    require=sentinel.require
    require(0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),
            "invalid IR size or terminator")
    lines=ir[:-1].decode("ascii").split("\n")
    header=re.fullmatch(r"DURIR ([1-7]) i64-checked",lines[0])
    require(header,"unsupported canonical inventory header")
    version=int(header[1])
    functions=[]
    prev=""
    highest=1
    i=1
    while i<len(lines):
        h=lines[i].split(" ")
        i+=1
        require(4<=len(h)<=4+MAX_PARAMS and h[0]=="fn",
                "invalid function header")
        name,params=h[1],h[4:]
        require(NAME.fullmatch(name) and name>prev and len(functions)<MAX_FUNCTIONS
                and all(NAME.fullmatch(p) for p in params) and len(set(params))==len(params),
                "invalid, unordered, duplicate or excessive names")
        require(name!="main" or not params,"main must be nullary")
        require(DECIMAL.fullmatch(h[2]) and DECIMAL.fullmatch(h[3]),
                "invalid canonical source span")
        start,end=int(h[2]),int(h[3])
        require(0<=start<end<=sentinel.MAX_SOURCE and
                (source_size is None or end<=source_size),"source span outside bound")
        prev=name
        ops=[]
        while i<len(lines) and lines[i]!="end":
            row=lines[i]; i+=1
            require(len(ops)<MAX_OPS,"inventory function operation limit")
            if row in SIMPLE:
                op,val=row,None
                if op in ("shl","shr"):
                    highest=max(highest,7)
                elif op in ("bitand","bitor","bitxor","bitnot"):
                    highest=max(highest,6)
                elif op in ("div","rem"):
                    highest=max(highest,5)
                elif op in ("eq","ne","lt","le","gt","ge","ret"):
                    highest=max(highest,3)
            else:
                m=INT64.fullmatch(row)
                if m:
                    op,val="const",int(m[1])
                    require(-(1<<63)<=val<(1<<63),"integer operand outside signed i64")
                else:
                    m=INDEX.fullmatch(row)
                    require(m,"unknown or malformed inventory instruction")
                    op,val=m[1],int(m[2])
                    if op=="arg":
                        require(val<len(params),"argument index outside signature")
                    elif op=="call":
                        highest=max(highest,2)
                        require(val<MAX_FUNCTIONS,"call index outside inventory bound")
                    elif op in ("bind","local"):
                        highest=max(highest,2)
                        require(val<MAX_OPS,"local index outside inventory bound")
                    elif op=="brfalse":
                        highest=max(highest,3)
                        require(len(ops)<val<MAX_OPS,"branch index outside forward bound")
            ops.append((op,val))
        require(i<len(lines) and ops,"unterminated or empty inventory function")
        i+=1
        if sum(op=="brfalse" for op,_ in ops)>1:
            highest=max(highest,4)
        functions.append((name,ops))
    require(functions and any(name=="main" for name,_ in functions),
            "missing main function")
    require(version==highest,"noncanonical inventory format version")
    for _,ops in functions:
        for op,value in ops:
            if op=="call":
                require(value<len(functions) and functions[value][0]!="main",
                        "unknown or forbidden inventory call target")
            elif op=="brfalse":
                require(value<len(ops),"branch target outside function")
    return [name for name,_ in functions]


def verify_inventory(dur,source_path,ir_path,object_path):
    r={"profile":REPORT_PROFILE,"scope":SCOPE,"status":"UNVERIFIED",
       "counts":{"total":0,"verified":0,"unverified":0},"functions":[]}
    # Exactly one replay of the immutable bounded source snapshot. It also
    # snapshots the object and IR, sets hashes, and refuses byte mismatch.
    snapshots=verify_source.replay_inputs(dur,source_path,ir_path,object_path,r)
    if snapshots is None:
        return r
    source,ir,obj=snapshots
    try:
        entries=names(ir,len(source))
        # Do not publish even a first positive report until the complete
        # inventory has been parsed and all leaf calls have finished.
        reports=[sentinel.check(ir,obj,name,source) for name in entries]
    except (ValueError,struct.error) as error:
        r["reason"]=str(error)
        return r
    passed=sum(f["status"]=="VERIFIED_LEAF" for f in reports)
    total=len(entries)
    r["functions"]=reports
    r["counts"]={"total":total,"verified":passed,"unverified":total-passed}
    if total and passed==total:
        r["status"]="ALL_LEAVES_VERIFIED"
    elif passed:
        r.update(status="PARTIALLY_VERIFIED",
                 reason="one or more declared functions lack bounded machine proof")
    else:
        r["reason"]="no declared function has a bounded machine proof"
    return r


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur",required=True,type=Path,help="trusted local dur-genesis executable path")
    p.add_argument("source",type=Path)
    p.add_argument("ir",type=Path)
    p.add_argument("object",type=Path)
    a=p.parse_args()
    result=verify_inventory(a.dur,a.source,a.ir,a.object)
    print(json.dumps(result,sort_keys=True))
    sys.exit(0 if result["status"]=="ALL_LEAVES_VERIFIED" else 3 if
             result["status"]=="SOURCE_IR_MISMATCH" else 2)
