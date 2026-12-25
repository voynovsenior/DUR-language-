"""Independent exact machine path proof for two ordered checked i64 steps including multiply."""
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
PROFILES={ARM:"dur3-l5-ir8-mul-composition-macho-arm64-v1",X64:"dur3-l5-ir8-mul-composition-elf-x86_64-v1"}
SCOPE=("Selected pure three-input i64 leaf, two ordered checked add/sub/mul operations including multiply, "
       "three symbolic machine paths with signed overflow guards; valid platform return address/stack "
       "and writable aligned 8-byte output disjoint from code and live stack. Success stores once/status0; "
       "either overflow returns status1 without store, first overflow suppresses second operation. "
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
        require(len(f) in (5,8) and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<arm.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result=="i64" and arm.SPAN.fullmatch(start) and arm.SPAN.fullmatch(end)
                and 0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span or return type")
        previous=name
        if name=="main":
            require(not params and rows[i:i+3]==["const 0","ret","end"],"invalid trivial main")
            kind="main"; code=ordered.ARM_MAIN if target==ARM else ordered.X64_MAIN; i+=3
        else:
            require(len(params)==3,"requires three signed i64 inputs")
            pairs=[p.split(":") for p in params]
            require(all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==3,"invalid parameters")
            require(len(rows)-i>=7 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+2] in ("add","sub","mul")
                    and rows[i+3]=="arg 2" and rows[i+4] in ("add","sub","mul") and rows[i+5:i+7]==["ret","end"],
                    "not canonical two ordered checked operations")
            p,q=rows[i+2],rows[i+4];require("mul" in (p,q),"requires checked multiply in ordered pair")
            expressions[name]=(p,q);kind="checked-"+p+"-"+q;i+=7
            if target==ARM:
                if p=="mul":
                    first=(0x9b017c08,0x9b417c09,0xeb88fd3f)
                    if q=="mul":
                        code=first+(0x540000a1,0x9b027d09,0x9b427d08,0xeb89fd1f,0x54000060,
                                    0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000069,0xd65f03c0)
                    else:
                        second=0xab020108 if q=="add" else 0xeb020108
                        code=first+(0x54000061,second,0x54000067,0x52800020,0xd65f03c0,
                                    0x2a1f03e0,0xf9000068,0xd65f03c0)
                else:
                    first=0xab010009 if p=="add" else 0xeb010009
                    code=(first,0x540000a6,0x9b027d28,0x9b427d29,0xeb88fd3f,0x54000060,
                          0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0)
            else:
                first={"add":"48 01 f7","sub":"48 29 f7","mul":"48 0f af fe"}[p]
                second={"add":"48 01 d7","sub":"48 29 d7","mul":"48 0f af fa"}[q]
                code=bytes.fromhex(first)+bytes([0x70,len(bytes.fromhex(second))+2])+bytes.fromhex(second+" 71 06 b8 01 00 00 00 c3 48 89 39 31 c0 c3")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries,expressions

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sign_extend(x,n):
    return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target):
    """Decode actual operand fields, high/low signed multiply, compare
    and overflow branch polarity. Not a general machine decoder."""
    require(isinstance(actual,bytes) and len(actual) in ((44,52) if target==ARM else (23,24)),"incorrect multiply composition extent")
    ins={}
    if target==ARM:
        require(len(actual)%4==0,"unaligned ARM code")
        for i,(word,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i; nxt=pc+4
            opcode=word&0xffe0fc00
            if opcode in (0xab000000,0xeb000000):
                rd,rn,rm=word&31,(word>>5)&31,(word>>16)&31
                require(rd in (8,9) and rn in (0,8,9) and rm in (1,2),"unexpected ARM checked operand")
                op=("arith","add" if opcode==0xab000000 else "sub",rd,rn,rm)
            elif opcode in (0x9b007c00,0x9b407c00):
                rd,rn,rm=word&31,(word>>5)&31,(word>>16)&31
                require(rd in (8,9) and rn in (0,8,9) and rm in (1,2),"unexpected ARM multiply operand")
                op=("mullow" if opcode==0x9b007c00 else "mulhigh",rd,rn,rm)
            elif word&0xffe0fc1f==0xeb80fc1f:
                rn,rm=(word>>5)&31,(word>>16)&31
                require({rn,rm}=={8,9},"unexpected compare high against low sign")
                op=("mulcmp",rn,rm) # CMP Xhigh,Xlow,ASR #63
            elif word&0xff000010==0x54000000:
                cc=word&15;require(cc in (0,1,6,7),"requires overflow/equality condition")
                op=("branch","V" if cc in (6,7) else "Z",cc in (1,6),pc+4*sign_extend((word>>5)&0x7ffff,19))
            elif word==0x52800020:op=("status",1)
            elif word==0x2a1f03e0:op=("status",0)
            elif word in (0xf9000068,0xf9000069):op=("store",word&31)
            elif word==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM multiply composition instruction")
            ins[pc]=(nxt,op)
        initial={0:"a",1:"b",2:"c"}
    elif target==X64:
        pc=0
        while pc<len(actual):
            start=pc
            if actual[pc:pc+2]==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc:pc+5]==b"\xb8\x01\x00\x00\x00":op=("status",1);pc+=5
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            elif actual[pc] in (0x70,0x71):
                require(pc+2<=len(actual),"truncated x86 branch")
                op=("branch","V",actual[pc]==0x70,pc+2+sign_extend(actual[pc+1],8));pc+=2
            elif actual[pc:pc+3]==b"\x48\x89\x39":op=("store",7);pc+=3
            elif actual[pc:pc+3]==b"\x48\x0f\xaf":
                require(pc+4<=len(actual),"truncated x64 IMUL")
                mod,reg,rm=actual[pc+3]>>6,(actual[pc+3]>>3)&7,actual[pc+3]&7
                require(mod==3 and reg==7 and rm in (6,2),"unexpected x64 IMUL operands")
                op=("arith","mul",reg,reg,rm);pc+=4
            else:
                raw=actual[pc:pc+3];require(len(raw)==3 and raw[0]==0x48 and raw[1] in (0x01,0x29),"unsupported x64 checked instruction")
                mod,reg,rm=raw[2]>>6,(raw[2]>>3)&7,raw[2]&7
                require(mod==3 and rm==7 and reg in (6,2),"unexpected x64 checked operands")
                op=("arith","add" if raw[1]==0x01 else "sub",rm,rm,reg);pc+=3
            ins[start]=(pc,op)
        require(pc==len(actual),"inexact instruction extent")
        initial={7:"a",6:"b",2:"c"}
    else:raise sentinel.Unknown("unsupported machine target")
    for pc,(nxt,op) in ins.items():
        if op[0]=="branch":require(nxt in ins and op[3] in ins and op[3]>pc,"invalid or backward overflow branch destination")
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
            walk(nxt,new,("V",expr),guards,arith+(expr,),status,stores,depth+1)
        elif kind in ("mullow","mulhigh"):
            _,rd,rn,rm=op;require(rn in registers and rm in registers,"uninitialized symbolic multiply operand")
            expr=("mul",registers[rn],registers[rm]);new=dict(registers)
            if kind=="mullow":
                new[rd]=expr
                walk(nxt,new,flags,guards,arith+(expr,),status,stores,depth+1)
            else:
                require(bool(arith) and arith[-1]==expr,"signed high half is not from the same low product")
                new[rd]=("high",expr)
                walk(nxt,new,flags,guards,arith,status,stores,depth+1)
        elif kind=="mulcmp":
            _,rh,rl=op;require(rh in registers and rl in registers,"uninitialized symbolic high/low compare")
            high,low=registers[rh],registers[rl]
            require(isinstance(low,tuple) and low[0]=="mul" and high==("high",low)
                    and bool(arith) and arith[-1]==low,"compare is not high vs sign of same low product")
            # Z iff high equals sign extension of low; overflow iff NZ.
            walk(nxt,registers,("Z",low),guards,arith,status,stores,depth+1)
        elif kind=="branch":
            flagkind,polarity,destination=op[1:]
            require(flags is not None and flags[0]==flagkind,"overflow branch without matching arithmetic flag")
            expr=flags[1]
            walk(destination,registers,flags,guards+((expr,polarity),),arith,status,stores,depth+1)
            walk(nxt,registers,flags,guards+((expr,not polarity),),arith,status,stores,depth+1)
        elif kind=="status":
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
    p,q=expr;first=(p,"a","b");second=(q,first,"c")
    return {
        (((first,True),),(first,),1,()),
        (((first,False),(second,True)),(first,second),1,()),
        (((first,False),(second,False)),(first,second),0,(second,)),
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
                      symbolic_path_count=len(paths),overflow_paths=[{"step":1,"status":1,"stores":0},{"step":2,"status":1,"stores":0}],
                      success_path={"status":0,"stores":1},arithmetic_model="signed add/sub flags and widened signed product high/low; first overflow suppresses second step")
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
