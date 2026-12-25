"""Exact LLVM19 IR8 bitwise composition leaves; independent per-bit semantics."""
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
PROFILES={ARM:"dur3-l5-ir8-bitwise-composition-macho-arm64-v1",X64:"dur3-l5-ir8-bitwise-composition-elf-x86_64-v1"}
SCOPE=("Selected pure i64 binary bitwise leaf, exact machine symbol and four-row "
       "per-bit Boolean equivalence; valid platform return address/stack and valid writable aligned "
       "8-byte output disjoint from code and live stack. Exactly one result store, zero status. "
       "Not linked code, unwind, other symbols, native ARM execution, source correctness, "
       "fuel/trace or whole-program proof.")
require=sentinel.require

# Canonical source stack and exact emitted machine forms. Truth-table
# validation below is independent of this mapping; it evaluates both sides.
SHAPES={
 ("arg 0","arg 1","bitand","arg 1","bitxor"):("and-xor-b",(0x8a200028,0x2a1f03e0), "48 f7 d7 48 21 f7 48 89 3a"),
 ("arg 0","arg 1","bitor","arg 0","bitxor"):("or-xor-a",(0xaa010008,0xca000108,0x2a1f03e0), "48 09 fe 48 31 fe 48 89 32"),
 ("arg 0","bitnot","arg 1","bitand"):("not-a-and-b",(0x8a200028,0x2a1f03e0), "48 f7 d7 48 21 f7 48 89 3a"),
 ("arg 0","bitnot","arg 1","bitor"):("not-a-or-b",(0xaa200028,0x2a1f03e0), "48 f7 d7 48 09 f7 48 89 3a"),
 ("arg 0","arg 1","bitxor","bitnot"):("not-xor",(0xca210008,0x2a1f03e0), "48 31 f7 48 f7 d7 48 89 3a"),
 ("arg 0","arg 1","bitor","bitnot"):("not-or",(0xaa010008,0x2a1f03e0,0xaa2803e8), "48 09 f7 48 f7 d7 48 89 3a"),
 ("arg 0","arg 1","bitand","bitnot"):("not-and",(0x8a010008,0x2a1f03e0,0xaa2803e8), "48 21 f7 48 f7 d7 48 89 3a"),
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
            # No scanning an unbounded body: shapes have exactly 4 or 5 ops.
            match=[tuple(rows[i:i+n]) for n in (4,5) if rows[i+n:i+n+2]==["ret","end"]
                   and tuple(rows[i:i+n]) in SHAPES]
            require(len(match)==1,"not canonical supported bitwise composition")
            expression=match[0]; i+=len(expression)+2; expressions[name]=expression
            kind,ac,xc=SHAPES[expression]
            code=ac+(0xf9000048,0xd65f03c0) if target==ARM else bytes.fromhex(xc+" 31 c0 c3")
        entries[name]=(kind,code,[int(start),int(end)])
    require("main" in entries and selected in entries,"missing selected function or main")
    return entries,expressions

def parse_module(ir,selected,target):
    return parse(ir,selected,target)[0]

# Each 4-bit value is its Boolean truth table at rows (a,b) = 00,01,10,11.
A,B,MASK=0b1100,0b1010,0b1111
def inv(a):return a^MASK
def source_truth(expression):
    stack=[]
    for op in expression:
        if op=="arg 0":stack.append(A)
        elif op=="arg 1":stack.append(B)
        elif op=="bitnot":stack.append(inv(stack.pop()))
        else:
            b=stack.pop();a=stack.pop()
            stack.append({"bitand":a&b,"bitor":a|b,"bitxor":a^b}[op])
    require(len(stack)==1,"invalid source truth-table stack")
    return stack[0]

def machine_truth(actual,target):
    # Decode the exact independent semantics of admitted words/instructions.
    # No instruction in this subset depends on carries or crosses bit positions.
    state={0:A,1:B};written=[];status=None;returned=False
    def r(i):
        require(i in state,"read of uninitialized symbolic register")
        return state[i]
    if target==ARM:
        require(len(actual)%4==0,"unaligned ARM code")
        ops=[x[0] for x in struct.iter_unpack("<I",actual)]
        for pc,word in enumerate(ops):
            require(not returned,"instructions after return")
            if word==0x8a200028:state[8]=r(1)&inv(r(0)) # BIC
            elif word==0xaa200028:state[8]=r(1)|inv(r(0)) # ORN
            elif word==0xca210008:state[8]=r(0)^inv(r(1)) # EON
            elif word==0xaa010008:state[8]=r(0)|r(1)
            elif word==0xca000108:state[8]=r(8)^r(0)
            elif word==0x8a010008:state[8]=r(0)&r(1)
            elif word==0xaa2803e8:state[8]=inv(r(8))
            elif word==0x2a1f03e0:state[0]=0;status=0
            elif word==0xf9000048:written.append(r(8))
            elif word==0xd65f03c0:returned=True
            else:raise sentinel.Unknown("unsupported ARM bitwise machine instruction")
    elif target==X64:
        # State 0=RDI, 1=RSI, untouched RDX is output pointer.
        pc=0
        while pc<len(actual):
            require(not returned,"instructions after return")
            op=actual[pc:pc+3];pc+=3
            if op==b"\x48\xf7\xd7":state[0]=inv(r(0))
            elif op==b"\x48\x21\xf7":state[0]=r(0)&r(1)
            elif op==b"\x48\x09\xf7":state[0]=r(0)|r(1)
            elif op==b"\x48\x31\xf7":state[0]=r(0)^r(1)
            elif op==b"\x48\x09\xfe":state[1]=r(0)|r(1)
            elif op==b"\x48\x31\xfe":state[1]=r(0)^r(1)
            elif op==b"\x48\x89\x3a":written.append(r(0))
            elif op==b"\x48\x89\x32":written.append(r(1))
            elif op[:2]==b"\x31\xc0":status=0;pc-=1
            elif op[:1]==b"\xc3":returned=True;pc-=2
            else:raise sentinel.Unknown("unsupported x64 bitwise machine instruction")
        require(pc==len(actual),"inexact instruction extent")
    else:raise sentinel.Unknown("unsupported machine target")
    require(returned and len(written)==1 and status==0,"invalid result/status/return")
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
                      bit_truth_table=[(observed>>i)&1 for i in range(4)])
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
