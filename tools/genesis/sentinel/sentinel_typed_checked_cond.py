"""Actual LLVM19 signed conditional add/sub, including guarded speculative subtract."""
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

ARM=ordered.ARM;X64=ordered.X64
PROFILES={ARM:"dur3-l5-ir8-checked-conditional-macho-arm64-v1",X64:"dur3-l5-ir8-checked-conditional-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 conditional add/sub: a<0 selects a+b or a-b (both orders), "
       "a<b selects a+b else a-b. Exact decoded sign/ordered comparison and selected-arm overflow, "
       "including speculative subtract used for comparison without early trap. Valid platform return address/stack "
       "and writable aligned 8-byte output disjoint from code and live stack. Overflow status1/no-store; "
       "not linked code, unwind semantics, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
require=sentinel.require
A=("arg",0);B=("arg",1)
ADD=("add",A,B);SUB=("sub",A,B)
PATTERNS={
 ("arg 0","const 0","lt","brfalse 8","arg 0","arg 1","add","ret","arg 0","arg 1","sub","ret"):"signmix",
 ("arg 0","const 0","lt","brfalse 8","arg 0","arg 1","sub","ret","arg 0","arg 1","add","ret"):"signmixrev",
 ("arg 0","arg 1","lt","brfalse 8","arg 0","arg 1","add","ret","arg 0","arg 1","sub","ret"):"lessmix",
}

def template(kind,target):
    if target==ARM:
        if kind=="lessmix":
            return (0xeb010008,0x540000aa,0xab010008,0x540000c7,0x52800020,0xd65f03c0,
                    0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)
        first,second=(0xeb010008,0xab010008) if kind=="signmix" else (0xab010008,0xeb010008)
        return (0xb7f800a0,first,0x540000e7,0x52800020,0xd65f03c0,second,0x54000067,
                0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)
    if kind=="lessmix":
        return bytes.fromhex("48 89 f8 48 29 f0 7d 0b 48 01 f7 70 08 48 89 3a 31 c0 c3 71 06 b8 01 00 00 00 c3 48 89 02 31 c0 c3")
    first,second=(b"\x48\x29\xf7",b"\x48\x01\xf7") if kind=="signmix" else (b"\x48\x01\xf7",b"\x48\x29\xf7")
    return bytes.fromhex("48 85 ff 78 0b")+first+bytes.fromhex("71 0b b8 01 00 00 00 c3")+second+bytes.fromhex("70 f5 48 89 3a 31 c0 c3")

def parse(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(type(ir) is bytes and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(type(selected) is str and sentinel.ir5_name_ok(selected,True) and selected!="main","select conditional arithmetic leaf")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={};kinds={};previous="";i=1
    while i<len(rows):
        f=rows[i].split(" ");i+=1
        require(len(f) in (5,7) and f[0]=="fn","invalid function header")
        _,name,start,end,result,*params=f
        require(len(entries)<arm.MAX_FUNCS and name>previous and sentinel.ir5_name_ok(name,True),"invalid inventory")
        require(result=="i64" and arm.SPAN.fullmatch(start) and arm.SPAN.fullmatch(end) and
                0<=int(start)<int(end)<=sentinel.MAX_SOURCE,"invalid source span or return type")
        previous=name
        if name=="main":
            require(not params and rows[i:i+3]==["const 0","ret","end"],"invalid trivial main")
            kind="main";code=ordered.ARM_MAIN if target==ARM else ordered.X64_MAIN;i+=3
        else:
            pairs=[p.split(":") for p in params]
            require(len(params)==2 and all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==2,"invalid signed parameters")
            require(len(rows)>=i+13 and rows[i+12]=="end","invalid operation extent")
            kind=PATTERNS.get(tuple(rows[i:i+12]));require(kind is not None,"unsupported conditional arithmetic IR")
            code=template(kind,target);kinds[name]=kind;i+=13
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in kinds,"missing selected function or main")
    return entries,kinds

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sx(x,n):return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target):
    require(target in PROFILES and type(actual) is bytes and len(actual) in ((48,) if target==ARM else (27,33)),"invalid machine extent")
    ins={}
    if target==ARM:
        for i,(w,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i;nxt=pc+4;rd,rn,rm=w&31,(w>>5)&31,(w>>16)&31
            if w&0x7e000000==0x36000000:
                bit=((w>>31)&1)*32+((w>>19)&31)
                require(bit==63 and rd==0,"unsupported sign-bit test")
                op=("testbranch",rd,bool(w&0x01000000),pc+4*sx((w>>5)&0x3fff,14))
            elif w&0xffe0fc00 in (0xab000000,0xeb000000):
                require((rd,rn,rm)==(8,0,1),"invalid conditional arithmetic operands")
                op=("binary","add" if w&0xffe0fc00==0xab000000 else "sub",rd,rn,rm)
            elif w&0xff000010==0x54000000:
                cc=w&15;require(cc in (6,7,10,11),"invalid overflow or signed order condition")
                op=("branch","overflow" if cc in (6,7) else "lt",cc in (6,11),pc+4*sx((w>>5)&0x7ffff,19))
            elif w==0x52800020:op=("status",1)
            elif w==0x2a1f03e0:op=("status",0)
            elif w==0xf9000048:op=("store",8)
            elif w==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM conditional arithmetic instruction")
            ins[pc]=(nxt,op)
        initial={0:A,1:B}
    else:
        pc=0
        while pc<len(actual):
            start=pc
            if actual[pc:pc+3]==b"\x48\x85\xff":op=("test",7);pc+=3
            elif actual[pc:pc+3]==b"\x48\x89\xf8":op=("move",0,7);pc+=3
            elif actual[pc] in (0x70,0x71,0x78,0x79,0x7c,0x7d):
                require(pc+2<=len(actual),"truncated x86 branch")
                byte=actual[pc]
                pred="overflow" if byte in (0x70,0x71) else "negative" if byte in (0x78,0x79) else "lt"
                op=("branch",pred,byte in (0x70,0x78,0x7c),pc+2+sx(actual[pc+1],8));pc+=2
            elif actual[pc:pc+3] in (b"\x48\x01\xf7",b"\x48\x29\xf7",b"\x48\x29\xf0"):
                rd=actual[pc+2]&7;op=("binary","add" if actual[pc+1]==1 else "sub",rd,rd,6);pc+=3
            elif actual[pc:pc+5]==b"\xb8\x01\0\0\0":op=("status",1);pc+=5
            elif actual[pc:pc+2]==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc:pc+3] in (b"\x48\x89\x3a",b"\x48\x89\x02"):
                op=("store",7 if actual[pc+2]==0x3a else 0);pc+=3
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            else:raise sentinel.Unknown("unsupported x64 conditional arithmetic instruction")
            ins[start]=(pc,op)
        initial={7:A,6:B}
    for pc,(nxt,op) in ins.items():
        if op[0] in ("branch","testbranch"):
            require(nxt in ins and op[-1] in ins,"invalid branch target")
    return ins,initial

def machine_paths(actual,target):
    ins,initial=decode(actual,target);visited=set();paths=set()
    def walk(pc,regs,flag,guards,arith,status,stores,active):
        require(pc in ins and pc not in active and len(active)<len(ins),"invalid or cyclic symbolic CFG")
        visited.add(pc);active=active+(pc,);nxt,op=ins[pc];kind=op[0];new=dict(regs)
        def reg(n):
            require(n in regs and type(regs[n]) is tuple,"uninitialized symbolic register");return regs[n]
        if kind=="move":
            new[op[1]]=reg(op[2]);walk(nxt,new,flag,guards,arith,status,stores,active)
        elif kind=="test":
            walk(nxt,regs,{"negative":("negative",reg(op[1]))},guards,arith,status,stores,active)
        elif kind=="testbranch":
            pred=("negative",reg(op[1]));pol,dst=op[2:]
            walk(dst,regs,flag,guards+((pred,pol),),arith,status,stores,active)
            walk(nxt,regs,flag,guards+((pred,not pol),),arith,status,stores,active)
        elif kind=="binary":
            _,name,rd,rn,rm=op;l,r=reg(rn),reg(rm);expr=(name,l,r);new[rd]=expr
            flags={"overflow":("overflow",expr)}
            if name=="sub":flags["lt"]=("lt",l,r)
            walk(nxt,new,flags,guards,arith+(expr,),status,stores,active)
        elif kind=="branch":
            pred,pol,dst=op[1:];require(flag is not None and pred in flag,"branch without correct flags")
            guard=flag[pred]
            walk(dst,regs,flag,guards+((guard,pol),),arith,status,stores,active)
            walk(nxt,regs,flag,guards+((guard,not pol),),arith,status,stores,active)
        elif kind=="status":
            new[0]="status:"+str(op[1]);walk(nxt,new,None if target==X64 else flag,guards,arith,op[1],stores,active)
        elif kind=="store":walk(nxt,regs,flag,guards,arith,status,stores+(reg(op[1]),),active)
        elif kind=="ret":
            require(status in (0,1),"missing return status");p=(guards,arith,status,stores)
            require(p not in paths,"duplicate machine path");paths.add(p)
        else:raise sentinel.Unknown("unsupported symbolic operation")
    walk(0,initial,None,(),(),None,(),());require(visited==set(ins),"unaccounted machine instructions")
    return paths

def expected_paths(kind):
    pred=("lt",A,B) if kind=="lessmix" else ("negative",A)
    result=set()
    for selected in (False,True):
        expr=(ADD if selected else SUB) if kind!="signmixrev" else (SUB if selected else ADD)
        # lessmix may speculatively compute subtraction to produce the signed
        # comparison flags. Only the selected arm's overflow is observed.
        arith=(SUB,ADD) if kind=="lessmix" and selected else (expr,)
        for overflow in (False,True):
            result.add((((pred,selected),(("overflow",expr),overflow)),arith,1 if overflow else 0,() if overflow else (expr,)))
    return result

def check(ir,obj,name,target):
    report={"profile":PROFILES.get(target,"unsupported"),"target":target,"scope":SCOPE,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(type(obj) is bytes and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries,kinds=parse(ir,name,target);kind=kinds[name];_,code,span=entries[name]
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        if target==ARM:actual,offset=macho.selected_bytes(obj,entries,name);size=arm.verify(actual,code)
        else:actual,offset=elf.function_bytes(obj,entries,name);size=elf.verify(actual,code)
        paths=machine_paths(actual,target);require(paths==expected_paths(kind),"decoded machine/source conditional paths differ")
        report.update(status="VERIFIED_LEAF",proof_kind="checked-"+kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),overflow_paths=[{"selected_arm":i,"status":1,"stores":0} for i in ("then","else")],
                      success_path_count=2,speculative_subtraction=(kind=="lessmix"))
    except (sentinel.Unknown,UnicodeError,TypeError,ValueError) as err:
        report["reason"]=str(err)[:256]
        if offset is not None and getattr(err,"offset",None) is not None:report.update(instruction_offset=err.offset,object_offset=offset+err.offset)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=SCOPE);p.add_argument("ir",type=Path);p.add_argument("object",type=Path);p.add_argument("function");p.add_argument("--target",choices=PROFILES,required=True)
    a=p.parse_args()
    try:r=check(sentinel.read_bounded(a.ir,sentinel.MAX_IR,"IR"),sentinel.read_bounded(a.object,sentinel.MAX_OBJECT,"object"),a.function,a.target)
    except (sentinel.Unknown,OSError) as exc:r={"status":"UNVERIFIED","reason":str(exc)}
    print(json.dumps(r,sort_keys=True));sys.exit(0 if r["status"]=="VERIFIED_LEAF" else 2)
