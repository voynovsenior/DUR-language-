#!/usr/bin/env python3
"""Replay source once and verify every declared IR1 function's bounded leaf."""
import argparse
import json
from pathlib import Path
import re
import sys

import sentinel
import verify_source


REPORT_PROFILE="dur3-module-leaves-v1"


def names(ir):
    sentinel.require(0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR size or terminator")
    lines=ir[:-1].decode("ascii").split("\n")
    sentinel.require(lines[0]=="DURIR 1 i64-checked",
                     "only DURIR 1 supported by machine verification")
    result=[]
    in_function=False
    for line in lines[1:]:
        if not in_function:
            # Function names are bounded by the existing admitted IR1 profile.
            match=re.fullmatch(r"fn ([a-zA-Z_][a-zA-Z0-9_]{0,127}) [^\n]+",line)
            sentinel.require(match,"expected function header")
            name=match[1]
            sentinel.require(len(result)<128 and (not result or result[-1]<name),
                             "duplicate, out-of-order or excessive functions")
            result.append(name)
            in_function=True
        elif line=="end":
            in_function=False
        else:
            sentinel.require(not line.startswith("fn "),"nested function header")
    sentinel.require(not in_function and "main" in result,"unterminated function or missing main")
    return result


def verify_module(dur,source_path,ir_path,object_path):
    r={"profile":REPORT_PROFILE,"machine_profile":sentinel.PROFILE,
       "scope":"all declared IR1 function entries in object; additional symbols, linking, execution and whole-program safety excluded",
       "status":"UNVERIFIED","counts":{"total":0,"verified":0,"unverified":0},"functions":[]}
    snapshots=verify_source.replay_inputs(dur,source_path,ir_path,object_path,r)
    if snapshots is None:
        return r
    source,ir,obj=snapshots
    try:
        entries=names(ir)
    except (ValueError,UnicodeError) as e:
        r["reason"]=str(e)
        return r
    for name in entries:
        leaf=sentinel.check(ir,obj,name,source)
        # Shared input hashes appear once in the enclosing report.
        for key in ("profile","scope","ir_sha256","object_sha256","source_sha256"):
            leaf.pop(key,None)
        r["functions"].append(leaf)
    passed=sum(f["status"]=="VERIFIED_LEAF" for f in r["functions"])
    total=len(entries)
    r["counts"]={"total":total,"verified":passed,"unverified":total-passed}
    if total and passed==total:
        r["status"]="ALL_LEAVES_VERIFIED"
    else:
        r["reason"]="one or more declared functions lack bounded machine proof"
    return r


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dur",required=True,type=Path,help="trusted local dur-genesis executable path")
    p.add_argument("source",type=Path);p.add_argument("ir",type=Path);p.add_argument("object",type=Path)
    a=p.parse_args()
    result=verify_module(a.dur,a.source,a.ir,a.object)
    print(json.dumps(result,sort_keys=True))
    sys.exit(0 if result["status"]=="ALL_LEAVES_VERIFIED" else 3 if result["status"]=="SOURCE_IR_MISMATCH" else 2)
