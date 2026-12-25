"""Exact IR8 bounded constant-return conditionals, no object execution."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

import sentinel
import sentinel_typed_i64 as arm
import sentinel_typed_i64_elf as elf
import sentinel_typed_bool_cmp_macho as macho
import sentinel_typed_ordered_select as ordered

ARM=ordered.ARM; X64=ordered.X64
PROFILES={ARM:"dur3-l5-ir8-constant-select-macho-arm64-v1",X64:"dur3-l5-ir8-constant-select-elf-x86_64-v1"}
SCOPE=("Selected signed i64 comparison returning one of two positive ascending u16 literals "
       "in an i64 result; valid platform return address/stack and valid writable aligned 8-byte "
       "output disjoint from code and live stack. Exactly one result store, zero status, no arithmetic trap. "
       "Not linked code, unwind, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
CC={"eq":0,"ne":1,**ordered.CC}
JFALSE={"eq":0x75,"ne":0x74,**ordered.JFALSE}
CONST=re.compile(r"const ([1-9][0-9]{0,4})")
require=sentinel.require

def literal(row):
    m=CONST.fullmatch(row); require(m is not None,"requires canonical positive u16 constant")
    n=int(m[1]);require(n<=65535,"positive u16 constant exceeds range")
    return n

def parse_module(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected,True) and selected!="main","select conditional leaf")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={}; previous=""; i=1
    while i<len(rows):
        f=rows[i].split(" "); i+=1
        require(len(f) in (5,7) and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<arm.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result=="i64" and arm.SPAN.fullmatch(start) and arm.SPAN.fullmatch(end)
                and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span or return type")
        previous=name
        if name=="main":
            require(not params and rows[i:i+3]==["const 0","ret","end"],"invalid trivial main")
            kind="main"; code=ordered.ARM_MAIN if target==ARM else ordered.X64_MAIN; i+=3
        else:
            require(len(params)==2,"requires binary signed i64")
            pairs=[p.split(":") for p in params]
            require(all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and pairs[0][0]!=pairs[1][0],"invalid parameters")
            require(len(rows)-i>=9 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+2] in CC
                    and rows[i+3]=="brfalse 6" and rows[i+5]=="ret" and rows[i+7:i+9]==["ret","end"],
                    "not canonical two-arm constant conditional")
            op=rows[i+2]; yes=literal(rows[i+4]); no=literal(rows[i+6]);i+=9
            require(yes<no,"requires distinct ascending positive u16 literals")
            kind="signed-constant-select-"+op
            if target==ARM:
                if no==yes+1:
                    # CMP; MOVZ W8,yes; MOV W0,WZR (flags unchanged);
                    # CSINC X8,X8,X8,cond: if true x8 else x8+1.
                    code=(0xeb01001f,0x52800008|(yes<<5),0x2a1f03e0,
                          0x9a880508|(CC[op]<<12),0xf9000048,0xd65f03c0)
                else:
                    # MOVZ W8,no and W9,yes zero-extend to i64; CSEL
                    # X8,X9,X8,cond chooses the literal dictated by CMP.
                    code=(0xeb01001f,0x52800008|(no<<5),0x52800009|(yes<<5),
                          0x9a880128|(CC[op]<<12),0x2a1f03e0,0xf9000048,0xd65f03c0)
            else:
                # CMP RDI,RSI; inverse Jcc rel8=10 lands exactly on byte
                # 15, the false arm's first instruction. MOV r/m64,imm32
                # sign extends: the admitted positive u16 is exact.
                def store(n):return bytes.fromhex("48 c7 02")+struct.pack("<I",n)+bytes.fromhex("31 c0 c3")
                code=bytes.fromhex("48 39 f7")+bytes([JFALSE[op],10])+store(yes)+store(no)
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries

def check(ir,obj,name,target):
    report={"profile":PROFILES.get(target,"unsupported"),"target":target,"scope":SCOPE,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries=parse_module(ir,name,target)
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        kind,code,span=entries[name]
        if target==ARM:
            actual,offset=macho.selected_bytes(obj,entries,name)
            size=arm.verify(actual,code)
        else:
            actual,offset=elf.function_bytes(obj,entries,name)
            size=elf.verify(actual,code)
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=size)
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:
            report.update(instruction_offset=err.offset,object_offset=offset+err.offset)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("ir",type=Path);p.add_argument("object",type=Path);p.add_argument("function");p.add_argument("--target",choices=PROFILES,required=True)
    a=p.parse_args()
    try:
        r=check(sentinel.read_bounded(a.ir,sentinel.MAX_IR,"IR"),sentinel.read_bounded(a.object,sentinel.MAX_OBJECT,"object"),a.function,a.target)
    except (sentinel.Unknown,OSError) as exc:r={"status":"UNVERIFIED","reason":str(exc)}
    print(json.dumps(r,sort_keys=True));sys.exit(0 if r["status"]=="VERIFIED_LEAF" else 2)
