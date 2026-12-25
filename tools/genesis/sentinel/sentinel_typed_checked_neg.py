"""Exact actual LLVM19 signed checked absolute value and negation compositions."""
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
PROFILES={ARM:"dur3-l5-ir8-checked-neg-macho-arm64-v1",X64:"dur3-l5-ir8-checked-neg-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 checked absolute value (a<0?-a:a), (-a)+b, (-a)-b or a-(-b). "
       "Exact decoded sign bit, NEG/NEGS signed overflow and ordered checked add/sub flags, all complete paths. "
       "Valid platform return address/stack and writable aligned 8-byte output disjoint from code and live stack. "
       "Overflow status1/no-store; first failed checked step suppresses second. Not linked code, unwind semantics, "
       "other symbols, native ARM execution, source correctness, fuel/trace or whole-program proof.")
require=sentinel.require
A=("arg",0);B=("arg",1)
PATTERNS={
 ("arg 0","const 0","lt","brfalse 7","arg 0","neg","ret","arg 0","ret"):"abs",
 ("arg 0","neg","arg 1","add","ret"):"negadd",
 ("arg 0","neg","arg 1","sub","ret"):"negsub",
 ("arg 0","arg 1","neg","sub","ret"):"subneg",
}
def template(kind,target):
    if target==ARM:
        if kind=="abs":return (0xb6f800a0,0xeb0003e0,0x54000067,0x52800020,0xd65f03c0,0xf9000020,0x2a1f03e0,0xd65f03c0)
        first=0xeb0103e8 if kind=="subneg" else 0xeb0003e8
        second={"negadd":0xab010108,"negsub":0xeb010108,"subneg":0xeb080008}[kind]
        return (first,0x54000066,second,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)
    if kind=="abs":return bytes.fromhex("48 85 ff 79 0b 48 f7 df 71 06 b8 01 00 00 00 c3 48 89 3e 31 c0 c3")
    first=bytes.fromhex("48 f7 de" if kind=="subneg" else "48 f7 df")
    second=bytes.fromhex("48 01 f7" if kind=="negadd" else "48 29 f7")
    return first+bytes.fromhex("70 05")+second+bytes.fromhex("71 06 b8 01 00 00 00 c3 48 89 3a 31 c0 c3")

def parse(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(type(ir) is bytes and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(type(selected) is str and sentinel.ir5_name_ok(selected,True) and selected!="main","select checked negation")
    rows=ir[:-1].decode("ascii").split("\n")
    require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={};kinds={};previous="";i=1
    while i<len(rows):
        f=rows[i].split(" ");i+=1
        require(len(f) in (5,6,7) and f[0]=="fn","invalid function header")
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
            require(len(params) in (1,2) and all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==len(params),"invalid signed parameters")
            endpc=i
            while endpc<len(rows) and rows[endpc]!="end" and endpc-i<=9:endpc+=1
            require(endpc<len(rows) and rows[endpc]=="end","invalid operation extent")
            kind=PATTERNS.get(tuple(rows[i:endpc]))
            require(kind is not None and len(params)==(1 if kind=="abs" else 2),"unsupported checked negation IR")
            code=template(kind,target);kinds[name]=kind;i=endpc+1
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in kinds,"missing selected function or main")
    return entries,kinds

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sx(x,n):return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target,arity):
    require(target in PROFILES and arity in (1,2) and type(actual) is bytes and
            len(actual)==((32 if arity==1 else 36) if target==ARM else 22),"invalid machine extent")
    ins={}
    if target==ARM:
        for i,(w,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i;nxt=pc+4;rd,rn,rm=w&31,(w>>5)&31,(w>>16)&31
            if w&0x7f000000==0x36000000:
                bit=((w>>31)&1)*32+((w>>19)&31)
                require(bit==63 and rd==0 and arity==1,"unsupported sign-bit test")
                op=("testbranch",rd,False,pc+4*sx((w>>5)&0x3fff,14))
            elif w&0xffe0fc00 in (0xab000000,0xeb000000):
                if rn==31:
                    require(w&0xffe0fc00==0xeb000000 and rm in (0,1) and rd in (0,8),"invalid NEGS")
                    op=("neg",rd,rm)
                else:
                    require(arity==2 and rd==8 and rn in (0,8) and rm in (1,8),"invalid checked binary operands")
                    op=("binary","add" if w&0xffe0fc00==0xab000000 else "sub",rd,rn,rm)
            elif w&0xff000010==0x54000000:
                cc=w&15;require(cc in (6,7),"invalid signed overflow condition")
                op=("branch","overflow",cc==6,pc+4*sx((w>>5)&0x7ffff,19))
            elif w==0x52800020:op=("status",1)
            elif w==0x2a1f03e0:op=("status",0)
            elif w&0xffc00000==0xf9000000:
                require(((w>>10)&0xfff)==0 and rn==arity and rd in (0,8),"invalid result-store addressing")
                op=("store",rd)
            elif w==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM checked negation instruction")
            ins[pc]=(nxt,op)
        initial={0:A} if arity==1 else {0:A,1:B}
    else:
        pc=0
        while pc<len(actual):
            start=pc
            if actual[pc:pc+3]==b"\x48\x85\xff":
                require(arity==1,"sign test requires unary");op=("test",7);pc+=3
            elif actual[pc:pc+2]==b"\x48\xf7":
                require(pc+3<=len(actual) and actual[pc+2] in (0xdf,0xde),"invalid NEG operand")
                reg=actual[pc+2]&7;op=("neg",reg,reg);pc+=3
            elif actual[pc] in (0x70,0x71,0x78,0x79):
                require(pc+2<=len(actual),"truncated x86 branch")
                byte=actual[pc];op=("branch","overflow" if byte in (0x70,0x71) else "negative",byte in (0x70,0x78),pc+2+sx(actual[pc+1],8));pc+=2
            elif actual[pc:pc+3] in (b"\x48\x01\xf7",b"\x48\x29\xf7"):
                require(arity==2,"invalid binary arity")
                op=("binary","add" if actual[pc+1]==1 else "sub",7,7,6);pc+=3
            elif actual[pc:pc+5]==b"\xb8\x01\0\0\0":op=("status",1);pc+=5
            elif actual[pc:pc+2]==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc:pc+3] in (b"\x48\x89\x3e",b"\x48\x89\x3a"):
                require(actual[pc+2]==(0x3e if arity==1 else 0x3a),"wrong x86 output pointer")
                op=("store",7);pc+=3
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            else:raise sentinel.Unknown("unsupported x64 checked negation instruction")
            ins[start]=(pc,op)
        initial={7:A} if arity==1 else {7:A,6:B}
    for pc,(nxt,op) in ins.items():
        if op[0] in ("branch","testbranch"):
            require(nxt in ins and op[-1] in ins and op[-1]>pc,"invalid or backward branch target")
    return ins,initial

def machine_paths(actual,target,arity):
    ins,initial=decode(actual,target,arity);visited=set();paths=set()
    def walk(pc,regs,flag,guards,arith,status,stores,depth):
        require(pc in ins and depth<=len(ins),"invalid symbolic CFG path");visited.add(pc);nxt,op=ins[pc]
        kind=op[0];new=dict(regs)
        def reg(n):
            require(n in regs and type(regs[n]) is tuple,"uninitialized symbolic register");return regs[n]
        if kind=="test":
            walk(nxt,regs,("negative",reg(op[1])),guards,arith,status,stores,depth+1)
        elif kind=="testbranch":
            pred=("negative",reg(op[1]));pol,dst=op[2:]
            walk(dst,regs,flag,guards+((pred,pol),),arith,status,stores,depth+1)
            walk(nxt,regs,flag,guards+((pred,not pol),),arith,status,stores,depth+1)
        elif kind in ("neg","binary"):
            if kind=="neg":_,rd,rn=op;expr=("neg",reg(rn))
            else:_,name,rd,rn,rm=op;expr=(name,reg(rn),reg(rm))
            new[rd]=expr;walk(nxt,new,("overflow",expr),guards,arith+(expr,),status,stores,depth+1)
        elif kind=="branch":
            pred,pol,dst=op[1:];require(flag is not None and flag[0]==pred,"branch without correct flags")
            walk(dst,regs,flag,guards+((flag,pol),),arith,status,stores,depth+1)
            walk(nxt,regs,flag,guards+((flag,not pol),),arith,status,stores,depth+1)
        elif kind=="status":
            new[0]="status:"+str(op[1]);walk(nxt,new,None if target==X64 else flag,guards,arith,op[1],stores,depth+1)
        elif kind=="store":
            walk(nxt,regs,flag,guards,arith,status,stores+(reg(op[1]),),depth+1)
        elif kind=="ret":
            require(status in (0,1),"missing return status");p=(guards,arith,status,stores)
            require(p not in paths,"duplicate machine path");paths.add(p)
        else:raise sentinel.Unknown("unsupported symbolic operation")
    walk(0,initial,None,(),(),None,(),0);require(visited==set(ins),"unaccounted machine instructions")
    return paths

def expected_paths(kind):
    if kind=="abs":
        sign=("negative",A);n=("neg",A);ov=("overflow",n)
        return {(((sign,False),),(),0,(A,)),(((sign,True),(ov,True)),(n,),1,()),
                (((sign,True),(ov,False)),(n,),0,(n,))}
    n=("neg",B if kind=="subneg" else A)
    second=("sub",A,n) if kind=="subneg" else ("add" if kind=="negadd" else "sub",n,B)
    first,ov=("overflow",n),("overflow",second)
    return {(((first,True),),(n,),1,()),(((first,False),(ov,True)),(n,second),1,()),
            (((first,False),(ov,False)),(n,second),0,(second,))}

def check(ir,obj,name,target):
    report={"profile":PROFILES.get(target,"unsupported"),"target":target,"scope":SCOPE,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(type(obj) is bytes and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries,kinds=parse(ir,name,target);kind=kinds[name];_,code,span=entries[name]
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        if target==ARM:actual,offset=macho.selected_bytes(obj,entries,name);size=arm.verify(actual,code)
        else:actual,offset=elf.function_bytes(obj,entries,name);size=elf.verify(actual,code)
        paths=machine_paths(actual,target,1 if kind=="abs" else 2)
        require(paths==expected_paths(kind),"decoded machine/source checked negation paths differ")
        report.update(status="VERIFIED_LEAF",proof_kind="checked-"+kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),overflow_paths=[{"step":i,"status":1,"stores":0} for i in range(1,2 if kind=="abs" else 3)],
                      success_path_count=2 if kind=="abs" else 1)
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
