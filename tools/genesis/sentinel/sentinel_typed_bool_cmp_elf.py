#!/usr/bin/env python3
"""Independent exact x86-64 ELF proof for six signed i64 -> Bool comparisons."""
import argparse
import json
from pathlib import Path
import sys
import sentinel_typed_i64_elf as elf
import sentinel_typed_i64 as typed
import sentinel
import verify_source
import os
import subprocess

PROFILE = "dur3-l5-ir8-i64-bool-comparison-elf-x86_64-v1"
SCOPE = ("Selected SysV AMD64 ELF symbol complete instruction interval; two signed i64 inputs in "
         "RDI, RSI; RDX valid writable one-byte output not overlapping live stack; valid return stack; "
         "one canonical 0/1 Bool byte and EAX status zero. Not linked code, source correctness, "
         "unwind, other functions, padding, fuel, Windows ABI or whole-program proof.")
CC = {"eq":0x94, "ne":0x95, "lt":0x9c, "ge":0x9d, "le":0x9e, "gt":0x9f}
MAIN = bytes.fromhex("48 c7 07 00 00 00 00 31 c0 c3")
require = sentinel.require

def parse_module(ir, selected):
    require(isinstance(ir, bytes) and 0 < len(ir) <= sentinel.MAX_IR and ir.endswith(b"\n"), "invalid input wire")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected, True) and selected!="main","select comparison leaf")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={}; previous=""; i=1
    while i<len(rows):
        f=rows[i].split(" "); i+=1
        require(len(f) in (5,7) and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<typed.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(typed.SPAN.fullmatch(start) and typed.SPAN.fullmatch(end) and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span")
        previous=name
        if name=="main":
            require(result=="i64" and not params and rows[i:i+3]==["const 0","ret","end"],"invalid trivial main")
            kind="main"; code=MAIN; i+=3
        else:
            require(result=="bool" and len(params)==2,"requires binary signed i64 -> bool")
            names=[]
            for p in params:
                pair=p.split(":")
                require(len(pair)==2 and pair[1]=="i64" and sentinel.ir5_name_ok(pair[0],False),"invalid parameter")
                names.append(pair[0])
            require(len(set(names))==2,"duplicate parameter")
            require(len(rows)-i>=5 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+2] in CC and rows[i+3:i+5]==["ret","end"],"not canonical comparison")
            op=rows[i+2]
            # CMP RDI,RSI computes flags of a-b. SETcc [RDX] writes precisely one byte.
            code=b"\x48\x39\xf7\x0f"+bytes([CC[op]])+b"\x02\x31\xc0\xc3"
            kind="signed-"+op; i+=5
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries

def base(name):
    return {"profile":PROFILE,"scope":SCOPE,"symbol":"dur8_"+str(name),"status":"UNVERIFIED"}

def check(ir,obj,name):
    report=base(name); offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries=parse_module(ir,name)
        report.update(ir_sha256=elf.digest(ir),object_sha256=elf.digest(obj))
        kind,code,span=entries[name]
        actual,offset=elf.function_bytes(obj,entries,name)
        size=elf.verify(actual,code)
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=size)
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:
            report.update(byte_offset=err.offset,object_offset=offset+err.offset)
    return report

def check_files(ip,op,name,*,source=None,dur=None):
    report=base(name)
    try:
        require((source is None)==(dur is None),"source replay needs both snapshots")
        ir=sentinel.read_bounded(ip,sentinel.MAX_IR,"IR"); obj=sentinel.read_bounded(op,sentinel.MAX_OBJECT,"object")
        if source is not None:
            src=sentinel.read_bounded(source,sentinel.MAX_SOURCE,"source")
            require(os.access(dur,os.X_OK),"compiler not executable")
            compiler=sentinel.read_bounded(dur,verify_source.COMPILER_LIMIT,"compiler")
            report.update(source_sha256=elf.digest(src),compiler_sha256=elf.digest(compiler),
                          ir_sha256=elf.digest(ir),object_sha256=elf.digest(obj),source_ir_match=False,
                          provenance_scope="exact trusted compiler regeneration only")
            reproduced=verify_source.lower_snapshot(compiler,src,typed=True)
            if reproduced!=ir:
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
