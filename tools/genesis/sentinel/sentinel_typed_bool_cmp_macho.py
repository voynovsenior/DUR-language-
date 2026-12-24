#!/usr/bin/env python3
"""Independent exact ARM64 Mach-O proof for six signed i64 -> Bool comparisons."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import sentinel
import sentinel_typed_i64 as arm
import sentinel_typed_bool_cmp_elf as shared
import verify_source

PROFILE="dur3-l5-ir8-i64-bool-comparison-macho-arm64-v1"
SCOPE=("Selected Apple ARM64 Mach-O symbol, complete exact function interval; X0/X1 signed i64, "
       "X2 valid writable one-byte output disjoint from executable code and live stack; LR valid return address. "
       "Returns W0=0 and writes one canonical 0/1 Bool byte. No native execution, linkage, other symbols, "
       "unwind semantics, source correctness, fuel/trace or whole-program claim.")
require=sentinel.require
COMPARE={"eq":0x1a9f17e8,"ne":0x1a9f07e8,"lt":0x1a9fa7e8,"ge":0x1a9fb7e8,"le":0x1a9fc7e8,"gt":0x1a9fd7e8}
MAIN=(0xaa0003e8,0x2a1f03e0,0xf900011f,0xd65f03c0)


def parse_module(ir,name):
    entries={}
    # Reuse independently admitted canonical IR syntax, NOT the x86 templates.
    for n,(kind,_,span) in shared.parse_module(ir,name).items():
        pattern=MAIN if n=="main" else (0xeb01001f,0x2a1f03e0,COMPARE[kind.removeprefix("signed-")],0x39000048,0xd65f03c0)
        entries[n]=(kind,pattern,span)
    return entries


def selected_bytes(obj,entries,name):
    # Existing strict Mach-O parser excludes text relocations and checks symbol namespace.
    code,offset=arm.function_bytes(obj,list(entries),name)
    # Strengthen this canonical profile: exact source inventory order and interval sizes
    # (including trivial main), and exact relocation destinations and compact-unwind metadata.
    expected_start=0; intervals={}
    for n,(_,pattern,_) in entries.items():
        b,off=arm.function_bytes(obj,list(entries),n)
        require(off==392+expected_start and len(b)==4*len(pattern),"unexpected symbol order, size or alias")
        intervals[n]=(expected_start,len(b));expected_start+=len(b)
    text=sentinel.unpack("16s16sQQIIIIIIII",obj,104)
    unwind=sentinel.unpack("16s16sQQIIIIIIII",obj,184)
    require(expected_start==text[3],"unaccounted text bytes")
    raw=sentinel.part(obj,unwind[4],unwind[3])
    for (n,(start,size)),row in zip(intervals.items(),struct.iter_unpack("<QIIQQ",raw)):
        require(row==(start,size,0x02000000,0,0),"unexpected compact-unwind metadata")
    relocation=sentinel.part(obj,unwind[6],8*unwind[7])
    rows=list(struct.iter_unpack("<II",relocation))
    require(rows==[(32*i,0x06000001) for i in reversed(range(len(entries)))],
            "noncanonical unwind relocations")
    # r_address points only to 8-byte function-address field within unwind.
    # unsigned, 64-bit, non-PC-relative, local section ordinal 1 (__text).
    return code,offset


def base(name):
    return {"profile":PROFILE,"scope":SCOPE,"symbol":"_dur8_"+str(name),"status":"UNVERIFIED"}


def check(ir,obj,name):
    r=base(name);offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries=parse_module(ir,name)
        r.update(ir_sha256=arm.digest(ir),object_sha256=arm.digest(obj))
        kind,pattern,span=entries[name]
        code,offset=selected_bytes(obj,entries,name)
        r.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=arm.verify(code,pattern))
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        r["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:
            r.update(instruction_offset=err.offset,object_offset=offset+err.offset)
    return r


def check_files(ip,op,name,*,source=None,dur=None):
    report=base(name)
    try:
        require((source is None)==(dur is None),"source replay needs both snapshots")
        ir=sentinel.read_bounded(ip,sentinel.MAX_IR,"IR");obj=sentinel.read_bounded(op,sentinel.MAX_OBJECT,"object")
        if source is not None:
            src=sentinel.read_bounded(source,sentinel.MAX_SOURCE,"source")
            require(os.access(dur,os.X_OK),"compiler not executable")
            compiler=sentinel.read_bounded(dur,verify_source.COMPILER_LIMIT,"compiler")
            report.update(source_sha256=arm.digest(src),compiler_sha256=arm.digest(compiler),
                          ir_sha256=arm.digest(ir),object_sha256=arm.digest(obj),source_ir_match=False,
                          provenance_scope="exact trusted compiler regeneration only")
            if verify_source.lower_snapshot(compiler,src,typed=True)!=ir:
                report.update(status="SOURCE_IR_MISMATCH",reason="trusted lowering differs")
                return report
            require(parse_module(ir,name)[name][2][1]<=len(src),"source span outside snapshot")
            report["source_ir_match"]=True
        report.update(check(ir,obj,name))
    except (sentinel.Unknown,OSError,UnicodeError,subprocess.SubprocessError) as err:
        report["reason"]=str(err)[:256]
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("ir",type=Path);p.add_argument("object",type=Path);p.add_argument("function")
    p.add_argument("--source",type=Path);p.add_argument("--dur",type=Path)
    a=p.parse_args();r=check_files(a.ir,a.object,a.function,source=a.source,dur=a.dur)
    print(json.dumps(r,sort_keys=True));sys.exit({"VERIFIED_LEAF":0,"SOURCE_IR_MISMATCH":3}.get(r["status"],2))
