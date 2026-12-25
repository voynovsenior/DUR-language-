"""Independent exact machine path proof for three ordered checked i64 add/sub steps."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

import sentinel
import sentinel_typed_i64 as arm
import sentinel_typed_i64_elf as elf
import sentinel_typed_bool_cmp_macho as macho
import sentinel_typed_ordered_select as ordered

ARM=ordered.ARM; X64=ordered.X64
PROFILES={ARM:"dur3-l5-ir8-checked-four-macho-arm64-v1",X64:"dur3-l5-ir8-checked-four-elf-x86_64-v1"}
SCOPE=("Selected pure four-input i64 leaf, three ordered checked add/sub operations, "
       "four symbolic machine paths with signed overflow guards; valid platform return address/stack "
       "and writable aligned 8-byte output disjoint from code and live stack. Success stores once/status0; "
       "any overflow returns status1 without store and suppresses all later operations. "
       "Not linked code, unwind, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
require=sentinel.require

def parse(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected,True) and selected!="main","select checked composition")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={}; expressions={}; previous=""; i=1
    while i<len(rows):
        f=rows[i].split(" "); i+=1
        require(len(f) in (5,9) and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<arm.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result=="i64" and arm.SPAN.fullmatch(start) and arm.SPAN.fullmatch(end)
                and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span or return type")
        previous=name
        if name=="main":
            require(not params and rows[i:i+3]==["const 0","ret","end"],"invalid trivial main")
            kind="main"; code=ordered.ARM_MAIN if target==ARM else ordered.X64_MAIN; i+=3
        else:
            require(len(params)==4,"requires four signed i64 inputs")
            pairs=[p.split(":") for p in params]
            require(all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==4,"invalid parameters")
            require(len(rows)-i>=9 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+2] in ("add","sub")
                    and rows[i+3]=="arg 2" and rows[i+4] in ("add","sub") and rows[i+5]=="arg 3"
                    and rows[i+6] in ("add","sub") and rows[i+7:i+9]==["ret","end"],
                    "not canonical three ordered checked operations")
            p,q,r=rows[i+2],rows[i+4],rows[i+6]
            expressions[name]=(p,q,r);kind="checked-"+p+"-"+q+"-"+r;i+=9
            if target==ARM:
                first=0xab010008 if p=="add" else 0xeb010008
                second=0xab020108 if q=="add" else 0xeb020108
                third=0xab030108 if r=="add" else 0xeb030108
                code=(first,0x540000a6,second,0x54000066,third,0x54000067,0x52800020,0xd65f03c0,
                      0x2a1f03e0,0xf9000088,0xd65f03c0)
            else:
                first="48 01 f7" if p=="add" else "48 29 f7"
                second="48 01 d7" if q=="add" else "48 29 d7"
                third="48 01 cf" if r=="add" else "48 29 cf"
                code=bytes.fromhex(first+" 70 0a "+second+" 70 05 "+third+" 71 06 b8 01 00 00 00 c3 49 89 38 31 c0 c3")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries,expressions

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sign_extend(x,n):
    return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target):
    """Decode restricted actual instructions with explicit register operands,
    overflow branch polarity and signed displacements. Not a general decoder."""
    require(isinstance(actual,bytes) and len(actual)==(44 if target==ARM else 27),"incorrect checked composition extent")
    ins={}
    if target==ARM:
        require(len(actual)%4==0,"unaligned ARM code")
        for i,(word,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i; nxt=pc+4
            opcode=word&0xffe0fc00
            if opcode in (0xab000000,0xeb000000):
                rd,rn,rm=word&31,(word>>5)&31,(word>>16)&31
                require(rd==8 and rn in (0,8) and rm in (1,2,3),"unexpected ARM checked operand")
                op=("arith","add" if opcode==0xab000000 else "sub",rd,rn,rm)
            elif word&0xff000010==0x54000000:
                cc=word&15;require(cc in (6,7),"requires overflow condition")
                op=("branch",cc==6,pc+4*sign_extend((word>>5)&0x7ffff,19))
            elif word==0x52800020:op=("status",1)
            elif word==0x2a1f03e0:op=("status",0)
            elif word==0xf9000088:op=("store",8)
            elif word==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM checked composition instruction")
            ins[pc]=(nxt,op)
        initial={0:"a",1:"b",2:"c",3:"d"}
    elif target==X64:
        pc=0
        while pc<len(actual):
            start=pc
            if actual[pc:pc+2]==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc:pc+5]==b"\xb8\x01\x00\x00\x00":op=("status",1);pc+=5
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            elif actual[pc] in (0x70,0x71):
                require(pc+2<=len(actual),"truncated x86 branch")
                op=("branch",actual[pc]==0x70,pc+2+sign_extend(actual[pc+1],8));pc+=2
            elif actual[pc:pc+3]==b"\x49\x89\x38":op=("store",7);pc+=3 # [R8],RDI
            else:
                raw=actual[pc:pc+3];require(len(raw)==3 and raw[0]==0x48 and raw[1] in (0x01,0x29),"unsupported x64 checked instruction")
                mod,reg,rm=raw[2]>>6,(raw[2]>>3)&7,raw[2]&7
                require(mod==3 and rm==7 and reg in (6,2,1),"unexpected x64 checked operand")
                op=("arith","add" if raw[1]==0x01 else "sub",rm,rm,reg);pc+=3
            ins[start]=(pc,op)
        require(pc==len(actual),"inexact instruction extent")
        initial={7:"a",6:"b",2:"c",1:"d"}
    else:raise sentinel.Unknown("unsupported machine target")
    # All actual branch destinations must be exact forward instruction starts.
    for pc,(nxt,op) in ins.items():
        if op[0]=="branch":require(nxt in ins and op[2] in ins and op[2]>pc,"invalid or backward overflow branch destination")
    return ins,initial

def machine_paths(actual,target):
    ins,initial=decode(actual,target)
    paths=set();visited=set()
    def walk(pc,registers,flags,guards,arith,status,stores,depth):
        require(pc in ins and depth<=len(ins),"invalid symbolic CFG path")
        visited.add(pc);nxt,op=ins[pc];kind=op[0]
        if kind=="arith":
            _,name,rd,rn,rm=op;require(rn in registers and rm in registers,"uninitialized symbolic arithmetic input")
            expr=(name,registers[rn],registers[rm]);new=dict(registers);new[rd]=expr
            walk(nxt,new,expr,guards,arith+(expr,),status,stores,depth+1)
        elif kind=="branch":
            require(flags is not None,"overflow branch without arithmetic flags")
            polarity,destination=op[1:]
            walk(destination,registers,flags,guards+((flags,polarity),),arith,status,stores,depth+1)
            walk(nxt,registers,flags,guards+((flags,not polarity),),arith,status,stores,depth+1)
        elif kind=="status":
            # The exact status instruction writes W0/EAX. x64 XOR clears
            # flags; ARM MOV leaves them unchanged. Neither model may
            # use stale machine status as arithmetic input.
            new=dict(registers)
            if target==ARM:new[0]="status:"+str(op[1])
            walk(nxt,new,None if target==X64 and op[1]==0 else flags,guards,arith,op[1],stores,depth+1)
        elif kind=="store":
            require(op[1] in registers,"uninitialized symbolic output")
            walk(nxt,registers,flags,guards,arith,status,stores+(registers[op[1]],),depth+1)
        elif kind=="ret":
            require(status in (0,1),"missing ABI result status")
            row=(guards,arith,status,stores)
            require(row not in paths,"duplicate symbolic machine path");paths.add(row)
        else:raise sentinel.Unknown("unsupported machine path operation")
    walk(0,initial,None,(),(),None,(),0)
    require(visited==set(ins),"unaccounted machine instructions")
    return paths

def expected_paths(expr):
    p,q,r=expr;first=(p,"a","b");second=(q,first,"c");third=(r,second,"d")
    return {
        (((first,True),),(first,),1,()),
        (((first,False),(second,True)),(first,second),1,()),
        (((first,False),(second,False),(third,True)),(first,second,third),1,()),
        (((first,False),(second,False),(third,False)),(first,second,third),0,(third,)),
    }

def check(ir,obj,name,target):
    report={"profile":PROFILES.get(target,"unsupported"),"target":target,"scope":SCOPE,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(isinstance(obj,bytes) and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries,expressions=parse(ir,name,target)
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        kind,code,span=entries[name]
        if target==ARM:
            actual,offset=macho.selected_bytes(obj,entries,name)
            size=arm.verify(actual,code)
        else:
            actual,offset=elf.function_bytes(obj,entries,name)
            size=elf.verify(actual,code)
        paths=machine_paths(actual,target)
        require(paths==expected_paths(expressions[name]),"decoded machine/source ordered overflow paths differ")
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),overflow_paths=[{"step":1,"status":1,"stores":0},{"step":2,"status":1,"stores":0},{"step":3,"status":1,"stores":0}],
                      success_path={"status":0,"stores":1},arithmetic_model="64-bit signed add/sub flags; earliest overflow suppresses later steps")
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
