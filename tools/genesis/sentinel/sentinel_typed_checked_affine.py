"""Independent exact affine checked machine leaves with modular coefficient proof."""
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
PROFILES={ARM:"dur3-l5-ir8-checked-affine-macho-arm64-v1",X64:"dur3-l5-ir8-checked-affine-elf-x86_64-v1"}
SCOPE=("Selected pure i64 affine leaf (a*k) +/- b, k=2,3,7,10, two ordered checked "
       "operations. Exact decoded low modular coefficient, matching signed high product and "
       "three ordered overflow paths. Valid platform return address/stack and writable aligned "
       "8-byte output disjoint from code and live stack. Earlier overflow suppresses later "
       "step; status1/no-store. Not linked code, unwind, other symbols, native ARM execution, "
       "source correctness, fuel/trace or whole-program proof.")
require=sentinel.require
SCALES={"const 2":2,"const 3":3,"const 7":7,"const 10":10}
MASK=(1<<64)-1
A=(1,0,0);B=(0,1,0)

def parse(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected,True) and selected!="main","select checked affine")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={}; expressions={}; previous=""; i=1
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
            require(len(params)==2,"requires two signed i64 inputs")
            pairs=[p.split(":") for p in params]
            require(all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==2,"invalid parameters")
            require(len(rows)-i>=7 and rows[i]=="arg 0" and rows[i+1] in SCALES
                    and rows[i+2:i+4]==["mul","arg 1"] and rows[i+4] in ("add","sub")
                    and rows[i+5:i+7]==["ret","end"],"not canonical checked affine")
            k,q=SCALES[rows[i+1]],rows[i+4];expressions[name]=(k,q);kind="checked-scale-"+str(k)+"-"+q;i+=7
            if target==ARM:
                mix=0xab010108 if q=="add" else 0xeb010108
                if k==2:head=(0xab000008,0x54000066)
                else:
                    low={3:(0x8b000408,),7:(0xd37df008,0xcb000108),
                         10:(0x8b000808,0xd37ff908)}[k]
                    head=(0x52800008|(k<<5),0x9b487c09)+low+(0xeb88fd3f,0x54000061)
                code=head+(mix,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)
            else:
                if k==2:head=bytes.fromhex("48 01 ff");mix=bytes.fromhex("48 01 f7" if q=="add" else "48 29 f7");store=bytes.fromhex("48 89 3a")
                else:head=bytes.fromhex("48 6b c7")+bytes([k]);mix=bytes.fromhex("48 01 f0" if q=="add" else "48 29 f0");store=bytes.fromhex("48 89 02")
                code=head+bytes.fromhex("70 05")+mix+bytes.fromhex("71 06 b8 01 00 00 00 c3")+store+bytes.fromhex("31 c0 c3")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries,expressions

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sign_extend(x,n):return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target):
    """Actual limited opcode/operand/shift/branch decoder."""
    require(isinstance(actual,bytes) and len(actual) in ((36,48,52) if target==ARM else (22,23)),"incorrect affine extent")
    ins={}
    if target==ARM:
        for i,(word,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i;nxt=pc+4
            opcode=word&0xffe0fc00;rd,rn,rm=word&31,(word>>5)&31,(word>>16)&31
            if opcode in (0xab000000,0xeb000000):
                require(rd==8 and rn in (0,8) and rm in (0,1),"unexpected flagged ARM affine operands")
                op=("checked","add" if opcode==0xab000000 else "sub",rd,rn,rm)
            elif word&0xffe0001f==0x52800008:
                k=(word>>5)&65535;require(k in (3,7,10),"unsupported affine constant")
                op=("const",rd,k)
            elif opcode==0x9b407c00:
                require((rd,rn,rm)==(9,0,8),"unexpected SMULH operands")
                op=("high",rd,rn,rm)
            elif word&0xffe00000 in (0x8b000000,0xcb000000):
                base=word&0xffe00000;shift=(word>>10)&63
                require(rd==8 and rn in (0,8) and rm==0 and shift in (0,1,2),"unexpected modular add/sub operands")
                op=("low","add" if base==0x8b000000 else "sub",rd,rn,rm,shift)
            elif word&0xffc00000==0xd3400000:
                immr=(word>>16)&63;imms=(word>>10)&63;shift=64-immr
                require(rd==8 and rn in (0,8) and shift in (1,3) and imms==63-shift,"not admitted LSL alias")
                op=("shift",rd,rn,shift)
            elif word&0xffe0fc1f==0xeb80fc1f:
                require((rn,rm)==(9,8),"unexpected compare high against low sign")
                op=("compare",rn,rm)
            elif word&0xff000010==0x54000000:
                cc=word&15;require(cc in (0,1,6,7),"requires overflow/equality condition")
                op=("branch","V" if cc in (6,7) else "Z",cc in (1,6),pc+4*sign_extend((word>>5)&0x7ffff,19))
            elif word==0x2a1f03e0:op=("status",0)
            elif word==0x52800020:op=("status",1)
            elif word==0xf9000048:op=("store",8)
            elif word==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM affine instruction")
            ins[pc]=(nxt,op)
        initial={0:A,1:B}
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
            elif actual[pc:pc+3] in (b"\x48\x89\x3a",b"\x48\x89\x02"):
                op=("store",7 if actual[pc+2]==0x3a else 0);pc+=3
            elif actual[pc:pc+2]==b"\x48\x6b":
                require(pc+4<=len(actual) and actual[pc+2]==0xc7,"unexpected IMUL immediate operands")
                k=sign_extend(actual[pc+3],8);require(k in (3,7,10),"unsupported IMUL scale")
                op=("scale",0,7,k);pc+=4
            else:
                raw=actual[pc:pc+3];require(len(raw)==3 and raw[0]==0x48 and raw[1] in (0x01,0x29),"unsupported x64 affine instruction")
                mod,reg,rm=raw[2]>>6,(raw[2]>>3)&7,raw[2]&7
                require(mod==3 and rm in (0,7) and reg in (6,7),"unexpected x64 affine operands")
                op=("checked","add" if raw[1]==0x01 else "sub",rm,rm,reg);pc+=3
            ins[start]=(pc,op)
        require(pc==len(actual),"inexact instruction extent")
        initial={7:A,6:B}
    else:raise sentinel.Unknown("unsupported machine target")
    for pc,(nxt,op) in ins.items():
        if op[0]=="branch":require(nxt in ins and op[3] in ins and op[3]>pc,"invalid or backward overflow branch destination")
    return ins,initial

def affine(v):
    require(type(v) is tuple and len(v)==3 and all(type(x) is int and 0<=x<=MASK for x in v),"not a modular affine value")
    return v

def scale(v,n):return tuple((x*n)&MASK for x in affine(v))
def combine(p,a,b):return tuple((x+y if p=="add" else x-y)&MASK for x,y in zip(affine(a),affine(b)))

def machine_paths(actual,target):
    ins,initial=decode(actual,target)
    paths=set();visited=set()
    def walk(pc,registers,flags,guards,arith,status,stores,depth):
        require(pc in ins and depth<=len(ins),"invalid symbolic CFG path")
        visited.add(pc);nxt,op=ins[pc];kind=op[0];new=dict(registers)
        def reg(n):
            require(n in registers,"uninitialized symbolic affine register");return registers[n]
        if kind=="checked":
            _,name,rd,rn,rm=op;left,right=affine(reg(rn)),affine(reg(rm));new[rd]=combine(name,left,right)
            if not arith:
                require(name=="add" and left==right==A,"first checked double must use input a twice");step=("scale",2)
            else:
                require(len(arith)==1 and arith[0][0]=="scale" and left==scale(A,arith[0][1]) and right==B,"second checked affine step differs")
                step=("mix",name,arith[0][1])
            walk(nxt,new,("V",step),guards,arith+(step,),status,stores,depth+1)
        elif kind=="scale":
            _,rd,rn,k=op;require(not arith and reg(rn)==A,"wrong IMUL source")
            new[rd]=scale(A,k);step=("scale",k)
            walk(nxt,new,("V",step),guards,arith+(step,),status,stores,depth+1)
        elif kind=="const":
            _,rd,k=op;require(not arith,"late affine literal");new[rd]=(0,0,k)
            walk(nxt,new,flags,guards,arith,status,stores,depth+1)
        elif kind=="high":
            _,rd,rn,rm=op;k=affine(reg(rm))[2]
            require(not arith and reg(rn)==A and reg(rm)==(0,0,k) and k in (3,7,10),"wrong signed high affine product operands")
            new[rd]=("high",k)
            walk(nxt,new,flags,guards,arith,status,stores,depth+1)
        elif kind=="low":
            _,name,rd,rn,rm,shift=op;require(not arith,"late modular affine operation")
            new[rd]=combine(name,reg(rn),scale(reg(rm),1<<shift))
            walk(nxt,new,flags,guards,arith,status,stores,depth+1)
        elif kind=="shift":
            _,rd,rn,shift=op;require(not arith,"late modular affine shift");new[rd]=scale(reg(rn),1<<shift)
            walk(nxt,new,flags,guards,arith,status,stores,depth+1)
        elif kind=="compare":
            _,rh,rl=op;high=reg(rh);low=affine(reg(rl))
            require(not arith and type(high) is tuple and len(high)==2 and high[0]=="high"
                    and low==scale(A,high[1]),"modular low coefficient differs from signed high product")
            step=("scale",high[1]);walk(nxt,new,("Z",step),guards,arith+(step,),status,stores,depth+1)
        elif kind=="branch":
            flagkind,polarity,destination=op[1:]
            require(flags is not None and flags[0]==flagkind,"affine branch without matching arithmetic flag")
            step=flags[1]
            walk(destination,registers,flags,guards+((step,polarity),),arith,status,stores,depth+1)
            walk(nxt,registers,flags,guards+((step,not polarity),),arith,status,stores,depth+1)
        elif kind=="status":
            new[0]="status:"+str(op[1])
            walk(nxt,new,None if target==X64 and op[1]==0 else flags,guards,arith,op[1],stores,depth+1)
        elif kind=="store":
            walk(nxt,registers,flags,guards,arith,status,stores+(affine(reg(op[1])),),depth+1)
        elif kind=="ret":
            require(status in (0,1),"missing ABI result status")
            row=(guards,arith,status,stores);require(row not in paths,"duplicate affine machine path");paths.add(row)
        else:raise sentinel.Unknown("unsupported affine machine path operation")
    walk(0,initial,None,(),(),None,(),0);require(visited==set(ins),"unaccounted machine instructions")
    return paths

def expected_paths(expr):
    k,q=expr;first=("scale",k);second=("mix",q,k);out=combine(q,scale(A,k),B)
    return {
        (((first,True),),(first,),1,()),
        (((first,False),(second,True)),(first,second),1,()),
        (((first,False),(second,False)),(first,second),0,(out,)),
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
            actual,offset=macho.selected_bytes(obj,entries,name);size=arm.verify(actual,code)
        else:
            actual,offset=elf.function_bytes(obj,entries,name);size=elf.verify(actual,code)
        paths=machine_paths(actual,target)
        require(paths==expected_paths(expressions[name]),"decoded machine/source affine ordered paths differ")
        k,q=expressions[name]
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),overflow_paths=[{"step":1,"status":1,"stores":0},{"step":2,"status":1,"stores":0}],
                      success_path={"status":0,"stores":1},modular_low_coefficients=[k,0,0],affine_result_coefficients=[k,1 if q=="add" else -1,0])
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
