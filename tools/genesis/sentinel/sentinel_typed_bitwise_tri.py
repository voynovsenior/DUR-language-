"""Exact LLVM19 IR8 three-input bitwise composition leaves; independent per-bit semantics."""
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
PROFILES={ARM:"dur3-l5-ir8-bitwise-tri-macho-arm64-v1",X64:"dur3-l5-ir8-bitwise-tri-elf-x86_64-v1"}
SCOPE=("Selected pure i64 three-input bitwise leaf, exact machine symbol and eight-row "
       "per-bit Boolean equivalence; valid platform return address/stack and valid writable aligned "
       "8-byte output disjoint from code and live stack. Exactly one result store, zero status. "
       "Not linked code, unwind, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
require=sentinel.require

# Canonical source stack and exact emitted machine forms. Truth-table
# validation below is independent of this mapping; it evaluates both sides.
SHAPES={
 ("arg 0","arg 1","bitand","arg 2","bitand"):("and3",(0x8a010008,0x2a1f03e0,0x8a020108),"48 21 f7 48 21 d7"),
 ("arg 0","arg 1","bitor","arg 2","bitor"):("or3",(0xaa010008,0x2a1f03e0,0xaa020108),"48 09 f7 48 09 d7"),
 ("arg 0","arg 1","bitxor","arg 2","bitxor"):("xor3",(0xca010008,0x2a1f03e0,0xca020108),"48 31 f7 48 31 d7"),
 ("arg 0","arg 1","bitor","arg 2","bitand"):("or-and",(0xaa010008,0x2a1f03e0,0x8a020108),"48 09 f7 48 21 d7"),
 ("arg 0","arg 1","bitand","arg 2","bitor"):("and-or",(0x8a010008,0x2a1f03e0,0xaa020108),"48 21 f7 48 09 d7"),
 ("arg 0","arg 1","bitand","arg 2","bitxor"):("and-xor",(0x8a010008,0x2a1f03e0,0xca020108),"48 21 f7 48 31 d7"),
 ("arg 0","arg 2","bitand","arg 1","arg 2","bitnot","bitand","bitor"):("mask-select",(0x8a220028,0x8a020009,0x2a1f03e0,0xaa080128),"48 31 f7 48 21 d7 48 31 f7"),
 ("arg 0","arg 1","bitand","arg 1","arg 2","bitand","bitor","arg 0","arg 2","bitand","bitor"):("majority",(0x8a020028,0x8a010009,0xaa080128,0x8a020009,0x2a1f03e0,0xaa090108),"48 89 f8 48 21 f0 48 21 d6 48 09 c6 48 21 d7 48 09 f7"),
}

def parse(ir,selected,target):
    require(target in PROFILES,"unsupported machine target")
    require(isinstance(ir,bytes) and 0<len(ir)<=sentinel.MAX_IR and ir.endswith(b"\n"),"invalid IR wire")
    require(isinstance(selected,str) and sentinel.ir5_name_ok(selected,True) and selected!="main","select bitwise leaf")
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
            # No scanning an unbounded body: shapes have exactly 5, 8 or 11 ops.
            match=[tuple(rows[i:i+n]) for n in (5,8,11) if rows[i+n:i+n+2]==["ret","end"]
                   and tuple(rows[i:i+n]) in SHAPES]
            require(len(match)==1,"not canonical supported bitwise composition")
            expression=match[0]; i+=len(expression)+2; expressions[name]=expression
            kind,ac,xc=SHAPES[expression]
            code=ac+(0xf9000068,0xd65f03c0) if target==ARM else bytes.fromhex(xc+" 48 89 39 31 c0 c3")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries,expressions

def parse_module(ir,selected,target):
    return parse(ir,selected,target)[0]

# Each 8-bit value is its Boolean truth table at rows (a,b,c)=000..111.
A,B,C,MASK=0xf0,0xcc,0xaa,0xff
def inv(a):return a^MASK
def source_truth(expression):
    stack=[]
    for op in expression:
        if op in ("arg 0","arg 1","arg 2"):stack.append((A,B,C)[int(op[4:])])
        elif op=="bitnot":stack.append(inv(stack.pop()))
        else:
            b=stack.pop();a=stack.pop()
            stack.append({"bitand":a&b,"bitor":a|b,"bitxor":a^b}[op])
    require(len(stack)==1,"invalid source truth-table stack")
    return stack[0]

def machine_truth(actual,target):
    # Decode actual operands and independent opcode semantics, not the
    # expected template mapping. Exact-byte admission precedes this model.
    written=[];returned=False
    def r(i):
        require(i in state,"read of uninitialized symbolic register")
        return state[i]
    if target==ARM:
        state={0:A,1:B,2:C}
        require(len(actual)%4==0,"unaligned ARM code")
        ops=[x[0] for x in struct.iter_unpack("<I",actual)]
        for word in ops:
            require(not returned,"instructions after return")
            if word==0x2a1f03e0:state[0]=0
            elif word==0xf9000068:written.append(r(8)) # STR X8,[X3]
            elif word==0xd65f03c0:returned=True
            else:
                opcode=word&0xffe0fc00 # mask only Rm, Rn, Rd
                rd=word&31;rn=(word>>5)&31;rm=(word>>16)&31
                require(opcode in (0x8a000000,0x8a200000,0xaa000000,0xca000000)
                        and rd in (8,9) and rn in (0,1,2,8,9) and rm in (0,1,2,8,9),
                        "unsupported ARM bitwise machine instruction")
                a,b=r(rn),r(rm)
                if opcode==0x8a200000:state[rd]=a&inv(b)
                elif opcode==0x8a000000:state[rd]=a&b
                elif opcode==0xaa000000:state[rd]=a|b
                else:state[rd]=a^b
        require(r(0)==0,"nonzero ARM ABI result status")
    elif target==X64:
        # x86 register numbers: RDI=7, RSI=6, RDX=2, RAX=0. RCX
        # exclusively holds output pointer. Exact MOV [RCX],RDI writes it.
        state={7:A,6:B,2:C};pc=0
        while pc<len(actual):
            require(not returned,"instructions after return")
            if actual[pc:pc+2]==b"\x31\xc0":state[0]=0;pc+=2;continue
            if actual[pc]==0xc3:returned=True;pc+=1;continue
            op=actual[pc:pc+3];require(len(op)==3 and op[0]==0x48,"unsupported x64 prefix or extent")
            pc+=3
            if op==b"\x48\x89\x39":written.append(r(7));continue
            mod,reg,rm=op[2]>>6,(op[2]>>3)&7,op[2]&7
            require(mod==3 and reg in (0,2,6,7) and rm in (0,2,6,7)
                    and op[1] in (0x89,0x21,0x09,0x31),"unsupported x64 bitwise machine instruction")
            source=r(reg)
            if op[1]==0x89:state[rm]=source
            elif op[1]==0x21:state[rm]=r(rm)&source
            elif op[1]==0x09:state[rm]=r(rm)|source
            else:state[rm]=r(rm)^source
        require(r(0)==0,"nonzero x64 ABI result status")
    else:raise sentinel.Unknown("unsupported machine target")
    require(returned and len(written)==1,"invalid result/store count/return")
    return written[0]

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
        expected=source_truth(expressions[name]);observed=machine_truth(actual,target)
        require(expected==observed,"machine/source per-bit truth table differs")
        report.update(status="VERIFIED_LEAF",proof_kind=kind,source_span=span,object_offset=offset,checked_bytes=size,
                      bit_truth_table=[(observed>>i)&1 for i in range(8)])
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
