#!/usr/bin/env python3
"""Independent exact x86-64 ELF proof for canonical Bool-ABI leaves."""
import argparse
import json
from pathlib import Path
import os
import subprocess
import sys
import sentinel
import sentinel_typed_i64 as typed
import sentinel_typed_i64_elf as elf
import verify_source

PROFILE="dur3-l5-ir8-bool-abi-leaf-elf-x86_64-v1"
SCOPE=("Selected exact x86-64 SysV ELF Bool identity, negation, equality or inequality leaf; DIL/SIL "
       "uint8 argument bytes, output RSI/RDX valid writable byte disjoint from live stack/code. All 256 "
       "byte values: canonical 0/1 succeed with canonical result; invalid byte returns status 1 without "
       "writing. No link, source correctness, arbitrary Bool control flow, whole program or Windows ABI.")
require=sentinel.require
SINGLE=bytes.fromhex("40 80 ff 01 76 06 b8 01 00 00 00 c3")
DOUBLE=bytes.fromhex("40 80 ff 01 77 06 40 80 fe 01 76 06 b8 01 00 00 00 c3 40 30 f7")
NOT=bytes.fromhex("40 f6 d7")
SUFFIX1=bytes.fromhex("40 80 e7 01 40 88 3e 31 c0 c3")
SUFFIX2=bytes.fromhex("40 80 e7 01 40 88 3a 31 c0 c3")
MAIN=bytes.fromhex("48 c7 07 00 00 00 00 31 c0 c3")

def parse_module(ir,selected):
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected,True) and selected!="main","select Bool leaf")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong IR header")
    entries={};previous="";i=1
    while i<len(rows):
        f=rows[i].split(" ");i+=1
        require(5<=len(f)<=7 and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<typed.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(typed.SPAN.fullmatch(start) and typed.SPAN.fullmatch(end) and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span")
        previous=name
        if name=="main":
            require(result=="i64" and not params and rows[i:i+3]==["const 0","ret","end"],"invalid main")
            kind="main";code=MAIN;i+=3
        else:
            require(result=="bool" and len(params) in (1,2),"requires Bool signature")
            names=[]
            for param in params:
                parts=param.split(":")
                require(len(parts)==2 and parts[1]=="bool" and sentinel.ir5_name_ok(parts[0],False),"invalid parameter")
                names.append(parts[0])
            require(len(set(names))==len(names),"duplicate parameter")
            if len(names)==1 and rows[i:i+3]==["arg 0","ret","end"]:
                kind="bool-identity";code=SINGLE+SUFFIX1;i+=3
            elif len(names)==1 and rows[i:i+4]==["arg 0","not","ret","end"]:
                kind="bool-negation";code=SINGLE+NOT+SUFFIX1;i+=4
            elif len(names)==2 and len(rows)-i>=5 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+2] in ("eq","ne") and rows[i+3:i+5]==["ret","end"]:
                kind="bool-"+rows[i+2];code=DOUBLE+(NOT if rows[i+2]=="eq" else b"")+SUFFIX2;i+=5
            else:
                raise sentinel.Unknown("unsupported Bool ABI leaf")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing function or main")
    return entries

def base(name):
    return {"profile":PROFILE,"scope":SCOPE,"symbol":"dur8_"+str(name),"status":"UNVERIFIED"}

def check(ir,obj,name):
    report=base(name);offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries=parse_module(ir,name);report.update(ir_sha256=elf.digest(ir),object_sha256=elf.digest(obj))
        kind,pattern,span=entries[name];actual,offset=elf.function_bytes(obj,entries,name)
        checked=elf.verify(actual,pattern)
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=checked)
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None: report.update(byte_offset=err.offset,object_offset=offset+err.offset)
    return report

def check_files(ip,op,name,*,source=None,dur=None):
    report=base(name)
    try:
        require((source is None)==(dur is None),"source replay needs both snapshots")
        ir=sentinel.read_bounded(ip,sentinel.MAX_IR,"IR");obj=sentinel.read_bounded(op,sentinel.MAX_OBJECT,"object")
        if source is not None:
            src=sentinel.read_bounded(source,sentinel.MAX_SOURCE,"source");require(os.access(dur,os.X_OK),"compiler not executable")
            compiler=sentinel.read_bounded(dur,verify_source.COMPILER_LIMIT,"compiler")
            report.update(source_sha256=elf.digest(src),compiler_sha256=elf.digest(compiler),
                          ir_sha256=elf.digest(ir),object_sha256=elf.digest(obj),source_ir_match=False,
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
