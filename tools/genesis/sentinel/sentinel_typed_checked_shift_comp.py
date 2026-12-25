"""Actual LLVM19 ordered checked shift/add machine paths, including ABI pointer provenance."""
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
PROFILES={ARM:"dur3-l5-ir8-shift-composition-macho-arm64-v1",X64:"dur3-l5-ir8-shift-composition-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 (a+b)<<c, (a+b)>>c, (a<<b)+c, (a>>b)+c. Exact decoded unsigned count guard "
       "before masked hardware shift, left-shift arithmetic reverse overflow check, ordered ADD signed overflow, "
       "and original ABI output pointer provenance. Valid return address/stack and writable aligned 8-byte output "
       "disjoint from code and live stack. Invalid count and overflow return ABI status1/no-store; guard paths "
       "distinguish their order but not distinct native status values. Not linked code, unwind semantics, "
       "other symbols, native ARM execution, source correctness, fuel/trace or whole-program proof.")
require=sentinel.require
A=("arg",0);B=("arg",1);C=("arg",2);P=("outptr",)
KINDS={"addshl":("add","shl"),"addshr":("add","shr"),"shladd":("shl","add"),"shradd":("shr","add")}
ARM_CODES={
 "addshl":(0xab010008,0x540000e6,0xf100fc5f,0x540000a8,0x9ac22109,0x9ac2292a,0xeb08015f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000069,0xd65f03c0),
 "addshr":(0xab010008,0x54000066,0xf101005f,0x54000063,0x52800020,0xd65f03c0,0x9ac22908,0x2a1f03e0,0xf9000068,0xd65f03c0),
 "shladd":(0xf100fc3f,0x540000e8,0x9ac12008,0x9ac12909,0xeb00013f,0x54000061,0xab020108,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0),
 "shradd":(0xf100fc3f,0x54000088,0x9ac12808,0xab020108,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0),
}
X64_CODES={k:bytes.fromhex(v) for k,v in {
 "addshl":"48 01 f7 70 1c 48 83 fa 3f 77 16 48 89 f8 48 89 ce 89 d1 48 d3 e0 49 89 c0 49 d3 f8 49 39 f8 74 06 b8 01 00 00 00 c3 48 89 06 31 c0 c3",
 "addshr":"48 01 f7 70 06 48 83 fa 3f 76 06 b8 01 00 00 00 c3 48 89 c8 89 d1 48 d3 ff 48 89 38 31 c0 c3",
 "shladd":"48 83 fe 3f 77 1c 48 89 c8 48 89 f1 48 89 fe 48 d3 e6 49 89 f0 49 d3 f8 49 39 f8 75 05 48 01 d6 71 06 b8 01 00 00 00 c3 48 89 30 31 c0 c3",
 "shradd":"48 83 fe 3f 77 0d 48 89 c8 89 f1 48 d3 ff 48 01 d7 71 06 b8 01 00 00 00 c3 48 89 38 31 c0 c3",
}.items()}

def parse(ir,selected,target,kinds_table=KINDS,arm_codes=ARM_CODES,x64_codes=X64_CODES,arity=3):
    require(arity in (2,3),"invalid profile arity")
    require(target in PROFILES,"unsupported machine target")
    require(type(ir) is bytes and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(type(selected) is str and sentinel.ir5_name_ok(selected,True) and selected!="main","select shift composition")
    rows=ir[:-1].decode("ascii").split("\n");require(rows[0]=="DURIR 8 i64-bool-checked","wrong typed header")
    entries={};kinds={};previous="";i=1
    while i<len(rows):
        f=rows[i].split(" ");i+=1
        require(len(f) in (5,5+arity) and f[0]=="fn","invalid function header")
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
            require(len(params)==arity and all(len(p)==2 and p[1]=="i64" and sentinel.ir5_name_ok(p[0],False) for p in pairs)
                    and len({p[0] for p in pairs})==arity,"invalid signed parameters")
            if arity==3:
                require(len(rows)>=i+7 and rows[i:i+2]==["arg 0","arg 1"] and rows[i+3]=="arg 2" and rows[i+5:i+7]==["ret","end"],"unsupported composition IR")
                kind=next((k for k,p in kinds_table.items() if p==(rows[i+2],rows[i+4])),None);i+=7
            else:
                require(len(rows)>=i+6 and rows[i+4:i+6]==["ret","end"],"unsupported unary composition IR")
                shape=rows[i:i+4]
                kind=next((k for k,(p,q) in kinds_table.items() if shape==(["arg 0","neg","arg 1",q] if p=="neg" else ["arg 0","arg 1",p,"neg"])),None);i+=6
            require(kind is not None,"unsupported ordered composition")
            code=(arm_codes if target==ARM else x64_codes)[kind];kinds[name]=kind
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in kinds,"missing selected function or main")
    return entries,kinds

def parse_module(ir,selected,target):return parse(ir,selected,target)[0]

def sx(x,n):return x-(1<<n) if (x>>(n-1))&1 else x

def decode(actual,target,arm_codes=ARM_CODES,x64_codes=X64_CODES,arity=3):
    sizes={len(v)*4 for v in arm_codes.values()} if target==ARM else {len(v) for v in x64_codes.values()}
    require(target in PROFILES and type(actual) is bytes and len(actual) in sizes,"invalid machine extent")
    ins={}
    if target==ARM:
        for i,(w,) in enumerate(struct.iter_unpack("<I",actual)):
            pc=4*i;nxt=pc+4;rd,rn,rm=w&31,(w>>5)&31,(w>>16)&31
            if w&0xffe0ffe0==0xeb0003e0:
                require(arity==2 and rd==8 and rm in (0,8),"invalid NEGS operands")
                op=("neg",rd,rm)
            elif rd!=31 and w&0xffe0fc00 in (0xab000000,0xeb000000):
                require(rd==8 and rn in (0,8) and rm in (1,2),"invalid ADD/SUB operands")
                op=("add" if w&0xffe0fc00==0xab000000 else "sub",rd,rn,rm)
            elif w&0xffe0fc00 in (0x9b007c00,0x9b407c00):
                require(rd in (8,9) and rn in (0,8,9) and rm in (1,2),"invalid MUL/SMULH operands")
                op=("mullow" if w&0xffe0fc00==0x9b007c00 else "mulhigh",rd,rn,rm)
            elif w&0xffe0fc1f==0xeb80fc1f:
                require({rn,rm}=={8,9},"invalid compare high with sign of low")
                op=("mulcmp",rn,rm)
            elif w==0xaa0003e8:
                op=("move",8,0)
            elif w&0xffe0fc00 in (0x8a000000,0xaa000000,0xca000000):
                require(rd in (8,9) and rn in (0,8) and rm in (1,2),"invalid logical operands")
                op=({0x8a000000:"bitand",0xaa000000:"bitor",0xca000000:"bitxor"}[w&0xffe0fc00],rd,rn,rm)
            elif w&0xffc0001f==0xf100001f:
                imm=(w>>10)&0xfff;require(imm in (63,64) and rn in (1,2),"invalid count comparison")
                op=("countcmp",rn,imm)
            elif w&0xffe0fc00 in (0x9ac02000,0x9ac02800):
                require(rd in (8,9,10) and rn in (0,8,9) and rm in (1,2),"invalid shift operands")
                op=("shl" if w&0xffe0fc00==0x9ac02000 else "shr",rd,rn,rm)
            elif w&0xffe0fc1f==0xeb00001f:
                require(rn in (8,9,10) and rm in (0,8,9),"invalid reverse-shift compare operands")
                op=("compare",rn,rm)
            elif w&0xff000010==0x54000000:
                cc=w&15;require(cc in (0,1,3,6,7,8,9,2),"unsupported branch condition")
                # map branch predicate to actual flag condition, preserving threshold/polarity.
                op=("branch",cc,pc+4*sx((w>>5)&0x7ffff,19))
            elif w==0x52800020:op=("status",1)
            elif w==0x2a1f03e0:op=("status",0)
            elif w&0xffc00000==0xf9000000:
                require((w>>10)&0xfff==0 and rn==arity and rd in (8,9),"invalid ARM store")
                op=("store",rd,rn)
            elif w==0xd65f03c0:op=("ret",)
            else:raise sentinel.Unknown("unsupported ARM checked shift instruction")
            ins[pc]=(nxt,op)
        initial={0:A,1:B,2:C,3:P} if arity==3 else {0:A,1:B,2:P}
    else:
        pc=0
        while pc<len(actual):
            start=pc;raw=actual[pc:pc+3]
            if actual[pc:pc+2]==b"\x48\x83":
                require(pc+4<=len(actual) and actual[pc+2] in (0xfe,0xfa) and actual[pc+3]==63,"invalid x64 count comparison")
                op=("countcmp",actual[pc+2]&7,63);pc+=4
            elif actual[pc] in (0x70,0x71,0x74,0x75,0x76,0x77):
                require(pc+2<=len(actual),"truncated x86 branch");op=("branch",actual[pc],pc+2+sx(actual[pc+1],8));pc+=2
            elif raw[:2]==b"\x48\xf7":
                require(arity==2 and len(raw)==3 and raw[2] in (0xd8,0xdf),"invalid x86 NEG operands")
                rd=raw[2]&7;op=("neg",rd,rd);pc+=3
            elif raw==b"\x48\x0f\xaf":
                require(pc+4<=len(actual),"truncated x86 IMUL")
                mod,rd,rm=actual[pc+3]>>6,(actual[pc+3]>>3)&7,actual[pc+3]&7
                require(mod==3 and rd in (6,7) and rm in (2,6) and rd!=rm,"invalid x86 IMUL operands")
                op=("mul",rd,rd,rm);pc+=4
            elif raw[:2] in (b"\x48\x01",b"\x48\x29") and len(raw)==3 and raw[2] in (0xf7,0xd6,0xd7):
                rd=raw[2]&7;op=("add" if raw[1]==1 else "sub",rd,rd,(raw[2]>>3)&7);pc+=3
            elif len(raw)==3 and raw[0]==0x48 and raw[1] in (0x21,0x09,0x31) and raw[2] in (0xf7,0xd6,0xd7):
                rd=raw[2]&7;op=({0x21:"bitand",0x09:"bitor",0x31:"bitxor"}[raw[1]],rd,rd,(raw[2]>>3)&7);pc+=3
            elif actual[pc:pc+2] in (b"\x48\x89",b"\x49\x89"):
                require(len(raw)==3,"truncated move/store")
                mod=raw[2]>>6;rs=(raw[2]>>3)&7;rd=(raw[2]&7)+(8 if raw[0]==0x49 else 0)
                require(rs in (0,1,2,6,7) and rd in (0,1,2,6,7,8),"unsupported move operands")
                if mod==3:op=("move",rd,rs)
                else:
                    require(mod==0 and raw[0]==0x48 and rd in ((0,6) if arity==3 else (0,2,6)),"unsupported store addressing")
                    op=("store",rs,rd)
                pc+=3
            elif actual[pc:pc+2] in (b"\x89\xd1",b"\x89\xf1"):
                op=("move32",1,(actual[pc+1]>>3)&7);pc+=2
            elif actual[pc:pc+2] in (b"\x48\xd3",b"\x49\xd3"):
                require(len(raw)==3,"truncated shift");mod,group=raw[2]>>6,(raw[2]>>3)&7
                rd=(raw[2]&7)+(8 if raw[0]==0x49 else 0)
                require(mod==3 and group in (4,7) and rd in (0,2,6,7,8),"invalid x64 shift operands")
                op=("shl" if group==4 else "shr",rd,rd,1);pc+=3
            elif raw in (b"\x49\x39\xf8",b"\x48\x39\xfe"):
                op=("compare",8 if raw[0]==0x49 else 6,7);pc+=3
            elif actual[pc:pc+5]==b"\xb8\x01\0\0\0":op=("status",1);pc+=5
            elif actual[pc:pc+2]==b"\x31\xc0":op=("status",0);pc+=2
            elif actual[pc]==0xc3:op=("ret",);pc+=1
            else:raise sentinel.Unknown("unsupported x64 checked shift instruction")
            ins[start]=(pc,op)
        initial={7:A,6:B,2:C,1:P} if arity==3 else {7:A,6:B,2:P}
    for pc,(nxt,op) in ins.items():
        if op[0]=="branch":require(nxt in ins and op[-1] in ins and op[-1]>pc,"invalid or backward branch target")
    return ins,initial

def machine_paths(actual,target,arm_codes=ARM_CODES,x64_codes=X64_CODES,arity=3):
    ins,initial=decode(actual,target,arm_codes,x64_codes,arity);visited=set();paths=set()
    def walk(pc,regs,flag,guards,arith,status,stores,active):
        require(pc in ins and pc not in active and len(active)<len(ins),"invalid symbolic CFG")
        visited.add(pc);active=active+(pc,);nxt,op=ins[pc];kind=op[0];new=dict(regs)
        def reg(n):
            require(n in regs and type(regs[n]) is tuple,"uninitialized symbolic register");return regs[n]
        def scalar(v):
            require(v!=P and v[0] in ("arg","add","sub","mul","neg","shl","shr","bitand","bitor","bitxor"),"not a scalar expression");return v
        if kind=="move":
            new[op[1]]=reg(op[2]);walk(nxt,new,flag,guards,arith,status,stores,active)
        elif kind=="move32":
            new[op[1]]=("lo32",scalar(reg(op[2])));walk(nxt,new,flag,guards,arith,status,stores,active)
        elif kind=="countcmp":
            expr=scalar(reg(op[1]));walk(nxt,regs,("count",expr,op[2]),guards,arith,status,stores,active)
        elif kind in ("shl","shr"):
            _,rd,rn,rc=op;value=scalar(reg(rn));count=reg(rc)
            if count[0]=="lo32":count=count[1]
            count=scalar(count)
            require((("invalid",count),False) in guards,"masked machine shift not preceded by valid full-width count guard")
            if kind=="shr" and value[0]=="shl" and value[2]==count:
                new[rd]=("roundtrip",value);next_arith=arith
            else:
                expr=(kind,value,count);new[rd]=expr;next_arith=arith+(expr,)
            walk(nxt,new,None,guards,next_arith,status,stores,active)
        elif kind=="compare":
            lhs,rhs=reg(op[1]),reg(op[2])
            require(lhs[0]=="roundtrip" and lhs[1][1]==rhs,"reverse-shift overflow compare does not match original input")
            walk(nxt,regs,("shift-overflow",lhs[1]),guards,arith,status,stores,active)
        elif kind in ("bitand","bitor","bitxor"):
            _,rd,rn,rm=op;new[rd]=(kind,scalar(reg(rn)),scalar(reg(rm)))
            # Pure total logical operation: constrain its resulting expression but do
            # not require its execution on an invalid-count no-result/no-store path.
            # Discard flags conservatively; later branches need a fresh checked predicate.
            walk(nxt,new,None,guards,arith,status,stores,active)
        elif kind in ("mullow","mulhigh"):
            _,rd,rn,rm=op;expr=("mul",scalar(reg(rn)),scalar(reg(rm)))
            if kind=="mullow":
                new[rd]=expr
                walk(nxt,new,None,guards,arith+(expr,),status,stores,active)
            else:
                require(arith and arith[-1]==expr,"signed high half is not from the same low product")
                new[rd]=("high",expr)
                walk(nxt,new,None,guards,arith,status,stores,active)
        elif kind=="mulcmp":
            high,low=reg(op[1]),reg(op[2])
            require(low[0]=="mul" and high==("high",low) and arith and arith[-1]==low,
                    "compare does not use high half and sign of the same low product")
            walk(nxt,regs,("mul-overflow",low),guards,arith,status,stores,active)
        elif kind=="neg":
            _,rd,rn=op;expr=("neg",scalar(reg(rn)));new[rd]=expr
            walk(nxt,new,("arith-overflow",expr),guards,arith+(expr,),status,stores,active)
        elif kind in ("add","sub","mul"):
            _,rd,rn,rm=op;expr=(kind,scalar(reg(rn)),scalar(reg(rm)));new[rd]=expr
            walk(nxt,new,("arith-overflow",expr),guards,arith+(expr,),status,stores,active)
        elif kind=="branch":
            cc,dst=op[1:];require(flag is not None,"branch without correct flags")
            if flag[0]=="count":
                if target==ARM:
                    require((flag[2]==63 and cc in (8,9)) or (flag[2]==64 and cc in (2,3)),"count guard threshold/polarity mismatch")
                    pol=cc in (8,2)
                else:require(flag[2]==63 and cc in (0x76,0x77),"invalid count branch");pol=cc==0x77
                pred=("invalid",flag[1])
            elif flag[0]=="arith-overflow":
                require(cc in ((6,7) if target==ARM else (0x70,0x71)),"invalid arithmetic overflow branch")
                pred=("overflow",flag[1]);pol=cc in (6,0x70)
            else:
                require(flag[0] in ("shift-overflow","mul-overflow") and cc in ((0,1) if target==ARM else (0x74,0x75)),"invalid shift/product overflow branch")
                pred=("overflow",flag[1]);pol=cc in (1,0x75)
            walk(dst,regs,flag,guards+((pred,pol),),arith,status,stores,active)
            walk(nxt,regs,flag,guards+((pred,not pol),),arith,status,stores,active)
        elif kind=="status":
            new[0]="status:"+str(op[1]);walk(nxt,new,None if target==X64 else flag,guards,arith,op[1],stores,active)
        elif kind=="store":
            require(reg(op[2])==P,"result store does not use original ABI output pointer")
            walk(nxt,regs,flag,guards,arith,status,stores+(scalar(reg(op[1])),),active)
        elif kind=="ret":
            require(status in (0,1) and regs.get(0)=="status:"+str(status),"missing or overwritten return status");p=(guards,arith,status,stores)
            require(p not in paths,"duplicate machine path");paths.add(p)
        else:raise sentinel.Unknown("unsupported symbolic operation")
    walk(0,initial,None,(),(),None,(),());require(visited==set(ins),"unaccounted machine instructions")
    return paths

def expected_paths(kind,kinds_table=KINDS,arity=3):
    first,second=kinds_table[kind];paths=set()
    def evaluate(op,l,r,guards,arith):
        if op in ("shl","shr"):
            pred=("invalid",r);paths.add((guards+((pred,True),),arith,1,()));guards+=((pred,False),)
        expr=(op,l) if op=="neg" else (op,l,r)
        if op not in ("bitand","bitor","bitxor"):arith+=(expr,)
        if op in ("shl","add","sub","mul","neg"):
            pred=("overflow",expr);paths.add((guards+((pred,True),),arith,1,()));guards+=((pred,False),)
        return expr,guards,arith
    v,g,a=evaluate(first,A,B,(),())
    v,g,a=evaluate(second,v,C if arity==3 else B,g,a);paths.add((g,a,0,(v,)))
    return paths

def check(ir,obj,name,target,kinds_table=KINDS,arm_codes=ARM_CODES,x64_codes=X64_CODES,profiles=PROFILES,scope=SCOPE,arity=3):
    report={"profile":profiles.get(target,"unsupported"),"target":target,"scope":scope,"symbol":("_dur8_" if target==ARM else "dur8_")+str(name),"status":"UNVERIFIED"}
    offset=None
    try:
        require(type(obj) is bytes and len(obj)<=sentinel.MAX_OBJECT,"invalid object")
        entries,kinds=parse(ir,name,target,kinds_table,arm_codes,x64_codes,arity);kind=kinds[name];_,code,span=entries[name]
        report.update(ir_sha256=hashlib.sha256(ir).hexdigest(),object_sha256=hashlib.sha256(obj).hexdigest())
        if target==ARM:actual,offset=macho.selected_bytes(obj,entries,name);size=arm.verify(actual,code)
        else:actual,offset=elf.function_bytes(obj,entries,name);size=elf.verify(actual,code)
        paths=machine_paths(actual,target,arm_codes,x64_codes,arity);require(paths==expected_paths(kind,kinds_table,arity),"decoded machine/source ordered shift paths differ")
        report.update(status="VERIFIED_LEAF",proof_kind="checked-"+kind,source_span=span,object_offset=offset,checked_bytes=size,
                      symbolic_path_count=len(paths),failure_path_count=len(paths)-1,success_path_count=1,
                      trap_status=1,trap_store_count=0,original_abi_pointer_provenance=True)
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
