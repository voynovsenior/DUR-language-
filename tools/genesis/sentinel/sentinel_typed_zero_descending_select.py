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
PROFILES={ARM:"dur3-l5-ir8-zero-descending-select-macho-arm64-v1",X64:"dur3-l5-ir8-zero-descending-select-elf-x86_64-v1"}
SCOPE=("Selected signed i64 comparison returning one of two distinct u16 literals, with a zero or descending pair "
       "in an i64 result; valid platform return address/stack and valid writable aligned 8-byte "
       "output disjoint from code and live stack. Exactly one result store, zero status, no arithmetic trap. "
       "Not linked code, unwind, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
CC={"eq":0,"ne":1,**ordered.CC}
JFALSE={"eq":0x75,"ne":0x74,**ordered.JFALSE}
CONST=re.compile(r"const (0|[1-9][0-9]{0,4})")
require=sentinel.require

def literal(row):
    m=CONST.fullmatch(row); require(m is not None,"requires canonical u16 constant")
    n=int(m[1]);require(n<=65535,"u16 constant exceeds range")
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
            require(yes!=no and (yes==0 or no==0 or yes>no),"requires distinct u16 literals with zero or descending order")
            kind="signed-zero-descending-select-"+op
            if target==ARM:
                cc=CC[op]
                if yes==0 or no==0:
                    nonzero=max(yes,no)
                    if nonzero & (nonzero-1)==0:
                        # CSET W8,desired = CSINC W8,WZR,WZR,inverse.
                        # If desired result is in the false arm, encode the
                        # original condition, otherwise encode its inverse.
                        encoded=cc if yes==0 else cc^1
                        cset=0x1a9f07e8|(encoded<<12)
                        shift=nonzero.bit_length()-1
                        body=(cset,)
                        if shift:
                            # UBFIZ X8,X8,#shift,#32 = UBFM immr=64-shift,
                            # imms=31; W8 was 0 or 1, so exact result 0/2^shift.
                            body+=(0xd3400000|((64-shift)<<16)|(31<<10)|(8<<5)|8,)
                        code=(0xeb01001f,0x2a1f03e0)+body+(0xf9000048,0xd65f03c0)
                    else:
                        # One non-power-of-two literal in W8; CSEL chooses
                        # it or XZR exactly according to original predicate.
                        select=0x9a8803e8 if yes==0 else 0x9a9f0108
                        code=(0xeb01001f,0x52800008|(nonzero<<5),0x2a1f03e0,
                              select|(cc<<12),0xf9000048,0xd65f03c0)
                elif yes==no+1:
                    # CSINC selects smaller false literal when inverse
                    # condition holds, increments exactly once otherwise.
                    code=(0xeb01001f,0x52800008|(no<<5),0x2a1f03e0,
                          0x9a880508|((cc^1)<<12),0xf9000048,0xd65f03c0)
                else:
                    # MOVZ W8,false and W9,true; CSEL X8,X9,X8,cond.
                    code=(0xeb01001f,0x52800008|(no<<5),0x52800009|(yes<<5),
                          0x9a880128|(cc<<12),0x2a1f03e0,0xf9000048,0xd65f03c0)
            else:
                # CMP RDI,RSI; inverse Jcc rel8=10 lands exactly on byte
                # 15, the false arm's first instruction. MOV r/m64,imm32
                # sign extends: the admitted u16 is exact.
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
