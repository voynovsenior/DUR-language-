#!/usr/bin/env python3
"""Independent exact Apple ARM64 Mach-O Bool byte ABI leaf verifier."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import sentinel
import sentinel_typed_i64 as arm
import sentinel_typed_bool_abi_elf as shared
import sentinel_typed_bool_cmp_macho as mach
import verify_source

PROFILE="dur3-l5-ir8-bool-abi-leaf-macho-arm64-v1"
SCOPE=("Selected exact Apple ARM64 Mach-O Bool identity, negation, equality or inequality leaf. "
       "ABI zero-extended uint8 inputs W0/W1, valid writable byte X1/X2 disjoint from live stack/code, LR valid. "
       "All 256 byte values: canonical 0/1 return success and canonical result, invalid byte status 1/no output store. "
       "No native execution, linkage, arbitrary Bool control-flow, source correctness or whole-program proof.")
require=sentinel.require
PATTERNS={
    "main":(0xaa0003e8,0x2a1f03e0,0xf900011f,0xd65f03c0),
    "bool-eq":(0x7100041f,0x54000069,0x52800020,0xd65f03c0,0x2a0003e8,0x7100083f,
               0x52800020,0x540000a2,0x4a010108,0x0a280008,0x2a1f03e0,0x39000048,0xd65f03c0),
    "bool-ne":(0x7100041f,0x54000068,0x7100083f,0x54000063,0x52800020,0xd65f03c0,
               0x2a0003e8,0x2a1f03e0,0x4a010108,0x12000108,0x39000048,0xd65f03c0),
    "bool-identity":(0x7100081f,0x54000063,0x52800020,0xd65f03c0,0x2a0003e8,0x2a1f03e0,
                     0x12000108,0x39000028,0xd65f03c0),
    "bool-negation":(0x2a0003e8,0x7100081f,0x52800020,0x54000082,0x0a280008,
                     0x2a1f03e0,0x39000028,0xd65f03c0),
}

def parse_module(ir,name):
    return {n:(kind,PATTERNS[kind],span) for n,(kind,_,span) in shared.parse_module(ir,name).items()}

def base(name):
    return {"profile":PROFILE,"scope":SCOPE,"symbol":"_dur8_"+str(name),"status":"UNVERIFIED"}

def check(ir,obj,name):
    report=base(name);offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries=parse_module(ir,name)
        report.update(ir_sha256=arm.digest(ir),object_sha256=arm.digest(obj))
        kind,pattern,span=entries[name];actual,offset=mach.selected_bytes(obj,entries,name)
        checked=arm.verify(actual,pattern)
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=checked)
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:
            report.update(instruction_offset=err.offset,object_offset=offset+err.offset)
    return report

def check_files(ip,op,name,*,source=None,dur=None):
    report=base(name)
    try:
        require((source is None)==(dur is None),"source replay needs both snapshots")
        ir=sentinel.read_bounded(ip,sentinel.MAX_IR,"IR");obj=sentinel.read_bounded(op,sentinel.MAX_OBJECT,"object")
        if source is not None:
            src=sentinel.read_bounded(source,sentinel.MAX_SOURCE,"source");require(os.access(dur,os.X_OK),"compiler not executable")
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
    except (sentinel.Unknown,OSError,UnicodeError,subprocess.SubprocessError) as err: report["reason"]=str(err)[:256]
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("ir",type=Path);p.add_argument("object",type=Path);p.add_argument("function")
    p.add_argument("--source",type=Path);p.add_argument("--dur",type=Path)
    a=p.parse_args();r=check_files(a.ir,a.object,a.function,source=a.source,dur=a.dur)
    print(json.dumps(r,sort_keys=True));sys.exit({"VERIFIED_LEAF":0,"SOURCE_IR_MISMATCH":3}.get(r["status"],2))
