#!/usr/bin/env python3
"""Independent, bounded translation validator. Does not execute input code."""
import argparse
import hashlib
import json
import os
import stat
import re
import struct
import sys
from pathlib import Path

PROFILE = "dur3-leaf-checked-macho-arm64-v5"
PROFILE_IR6 = "dur3-leaf-checked-macho-arm64-v6"
PROFILE_IR6_COMPOSE = "dur3-leaf-bitwise-truthtable-macho-arm64-v1"
PROFILE_IR7 = "dur3-leaf-checked-shift-macho-arm64-v1"
MASK = 2**64 - 1
MAX_OBJECT = 16 * 1024 * 1024
MAX_IR = 262144
MAX_SOURCE = 65536
MAX_COMMANDS = 1024
MAX_SECTIONS = 256
MAX_SYMBOLS = 32768
MAX_SYMBOL_NAME = 1024


class Unknown(ValueError):
    def __init__(self, message, offset=None):
        super().__init__(message)
        self.offset = offset


def require(ok, message, offset=None):
    if not ok:
        raise Unknown(message, offset)


def part(b, off, size):
    require(0 <= off <= len(b) and 0 <= size <= len(b) - off, "truncated object range")
    return b[off:off+size]


def unpack(fmt, buf, off=0):
    return struct.unpack("<"+fmt, part(buf, off, struct.calcsize("<"+fmt)))


def zname(table, off):
    require(0 <= off < len(table), "invalid string-table index")
    end = table.find(b"\0", off, off+MAX_SYMBOL_NAME+1)
    require(end >= 0, "unterminated or oversized symbol name")
    return table[off:end]


def function_bytes(b, name):
    magic, cpu, subtype, kind, ncmds, cmdlen, flags, reserved = unpack("8I", b)
    require((magic,cpu,subtype,kind,reserved) == (0xfeedfacf,0x0100000c,0,1,0),
            "requires a thin little-endian baseline ARM64 Mach-O relocatable object")
    require(len(b) <= MAX_OBJECT and ncmds <= MAX_COMMANDS, "object metadata exceeds profile limits")
    commands = part(b, 32, cmdlen)
    pos = 0
    sections = []
    symtab = None
    for _ in range(ncmds):
        tag, size = unpack("II", commands, pos)
        require(size >= 8 and size % 8 == 0, "malformed load command")
        cmd = part(commands, pos, size)
        if tag == 0x19:
            n, = unpack("I", cmd, 64)
            require(size == 72+80*n and len(sections)+n<=MAX_SECTIONS, "invalid or oversized segment section count")
            for j in range(n):
                s = 72+j*80
                nm, seg, addr, length, off, align, reloff, nr, sf = unpack("16s16sQQIIIII", cmd, s)
                sections.append((nm.rstrip(b'\0'), seg.rstrip(b'\0'), addr, length, off, nr, sf))
        elif tag == 2:
            require(symtab is None and size == 24, "invalid or duplicate symbol table")
            symtab = unpack("4I", cmd, 8)
        pos += size
    require(pos == cmdlen and symtab is not None, "malformed commands or missing symbols")
    symoff, nsyms, stroff, strlen = symtab
    require(nsyms <= MAX_SYMBOLS, "symbol count exceeds profile limit")
    entries = part(b, symoff, nsyms*16)
    strings = part(b, stroff, strlen)
    want = ("_dur3_"+name).encode("ascii")
    symbols = [(zname(strings, ix), typ, sec, desc, value)
               for ix,typ,sec,desc,value in struct.iter_unpack("<IBBHQ", entries)]
    matches = [s for s in symbols if s[0] == want]
    require(len(matches)==1, "expected exactly one matching external symbol")
    _, typ, sec, desc, value = matches[0]
    require(typ == 0xf and desc == 0 and 1 <= sec <= len(sections), "unsupported symbol linkage")
    nm, seg, addr, length, off, nr, sf = sections[sec-1]
    require((nm, seg)==(b"__text", b"__TEXT") and sf & 0x80000000 and not sf & 0xff and nr==0,
            "requires regular pure-instruction __TEXT,__text with no relocations")
    section = part(b, off, length)
    start = value-addr
    require(0 <= start < length and start%4==0, "invalid symbol start")
    # Fence every inspected path against the next symbol boundary.
    following = [v-addr for _,t,k,d,v in symbols if t & 0xe == 0xe and k == sec and v>value]
    end = min([length, *following])
    return section[start:end], off+start


def target(ir, name):
    require(0 < len(ir) <= MAX_IR and ir.endswith(b"\n"), "invalid IR size or terminator")
    lines = ir[:-1].decode("ascii").split("\n")
    if lines[0]=="DURIR 3 i64-checked":
        return target_ir3(lines,name)
    if lines[0]=="DURIR 7 i64-checked":
        return target_ir7(lines,name)
    if lines[0]=="DURIR 6 i64-checked":
        try:
            return target_ir6(lines,name)
        except Unknown:
            return target_ir6_compose(lines,name)
    if lines[0]=="DURIR 5 i64-checked":
        return target_ir5(lines,name)
    require(lines[0] == "DURIR 1 i64-checked", "unknown IR profile")
    i, fn_count, prev, found, has_main = 1, 0, "", None, False
    while i < len(lines):
        h = lines[i].split(" ")
        i += 1
        require(4 <= len(h) <= 20 and h[0] == "fn", "invalid function signature")
        fn_count += 1
        params = h[4:]
        require(fn_count <= 128 and h[1] > prev and len(set(params)) == len(params)
                and all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}",x) for x in [h[1], *params]),
                "invalid function or parameter names")
        prev = h[1]
        if h[1] == "main":
            has_main = True
            require(not params, "main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}", n) for n in h[2:4]), "invalid source span")
        span = list(map(int,h[2:4]))
        require(span[0] < span[1] <= 65536, "invalid source span")
        depth, num, expr, body = 0, 0, None, []
        while i<len(lines) and lines[i]!="end":
            row=lines[i]; i+=1; num+=1; body.append(row)
            require(num<=4096, "IR function too long")
            if row in ("add","sub","mul","neg"):
                needed=1 if row=="neg" else 2
                require(depth>=needed, "IR stack underflow")
                depth-=needed-1
            else:
                m = re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",row)
                require(m, "unknown or malformed IR instruction")
                op,n=m[1],int(m[2])
                require(0<=n<len(params) if op=="arg" else -(1<<63)<=n<(1<<63),
                        "operand outside profile")
                depth+=1
                expr=(op,n if op=="arg" else n & MASK)
        require(depth==1 and i<len(lines), "invalid or unterminated IR function")
        i+=1
        if h[1]==name:
            arithmetic = len(params)==2 and body in (["arg 0","arg 1","add"],["arg 0","arg 1","sub"],["arg 0","arg 1","mul"])
            negate = len(params)==1 and body==["arg 0","neg"]
            require((len(params)<=7 and num==1) or arithmetic or negate,
                    "only single-op leaves or direct checked add/sub/mul/neg supported")
            found=len(params),(body[2],0,1) if arithmetic else ("neg",0) if negate else expr,span
    require(has_main and found, "missing main or requested function")
    return found


def target_ir3(lines,name):
    """Recognize only a small admitted function-body language for IR3."""
    i, prev, count, result, has_main=1,"",0,None,False
    while i<len(lines):
        h=lines[i].split(" "); i+=1
        require(4<=len(h)<=20 and h[0]=="fn","invalid IR3 function header")
        params=h[4:]
        count+=1
        require(count<=128 and h[1]>prev and len(params)==len(set(params))
                and all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}",x) for x in [h[1],*params]),
                "invalid IR3 function or parameter names")
        prev=h[1]
        if h[1]=="main":
            has_main=True
            require(not params,"main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}",n) for n in h[2:4]),"invalid IR3 source span")
        span=list(map(int,h[2:4]))
        require(span[0]<span[1]<=65536,"invalid IR3 source span")
        body=[]
        while i<len(lines) and lines[i]!="end":
            body.append(lines[i]); i+=1
            require(len(body)<=8,"IR3 body outside narrow conditional module profile")
        require(i<len(lines),"unterminated IR3 function")
        i+=1
        expr=None
        if len(params)==2 and len(body)==8 and body[:2]==["arg 0","arg 1"] and body[3]=="brfalse 6":
            predicate=body[2]
            if predicate in ("lt","gt") and body[4:]==["arg 0","ret","arg 1","ret"]:
                expr=("select-args",predicate)
            elif predicate in ("lt","eq") and body[4:]==["const 1","ret","const 0","ret"]:
                expr=("select-bool",predicate)
        if expr is None:
            # Other declarations may only be plain leaves. Do not claim IR3
            # machine proof for those leaves or admit arbitrary unverified CFG.
            m=re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",body[0]) if len(body)==1 else None
            require(m,"IR3 body outside narrow conditional module profile")
            n=int(m[2])
            require(0<=n<len(params) if m[1]=="arg" else -(1<<63)<=n<(1<<63),"invalid IR3 leaf operand")
        if h[1]==name:
            require(expr is not None,"IR3 selected function is not a supported conditional")
            result=len(params),expr,span
    require(has_main and result,"missing main or selected conditional")
    return result


# Snapshot of Genesis preview lexer protected spellings and builtin registry.
# Kept independent of the compiler; changes to the frontend require review.
# Builtin parameter names are conservatively excluded too.
IR5_RESERVED = frozenset("""
Bytes BytesResult CastError IntMap IntResult IntVec Json LoopbackTcpCap Option Result
StorageReadCap Tuple Vec arg_count arg_text array_get array_len as async auto await bool
borrow_bytes break byte bytes_concat bytes_ends_with bytes_eq bytes_find bytes_from_hex
bytes_from_utf8 bytes_get bytes_is_utf8 bytes_len bytes_result_code bytes_result_ok
bytes_result_or bytes_slice bytes_starts_with bytes_to_hex bytes_to_utf8 cast char
char_code_point const continue contract deterministic drop ed25519_verify else enum extern
false float32 float64 float_to_int for i64_from_be i64_from_le i64_to_be i64_to_le if impl
import in int int128 int128_to_decimal_text int16 int32 int64 int8 int_map_get int_map_len
int_map_new int_map_remove int_map_set int_result_code int_result_ok int_result_or
int_to_decimal_text int_to_float json_decode json_encode json_get_int json_get_text
json_object json_set_int json_set_text loop match module move mut never own own_bytes
portable_path_valid print_text private pub pure ref replace_bytes return self sha256 spawn
state static storage_len_with storage_read_cap storage_read_with store_exists store_read
store_write_new string struct super tcp_exchange tcp_exchange_with tcp_loopback_cap
text_concat text_ends_with text_eq text_find text_len text_scalar_count text_starts_with
trait true try_bytes_from_hex try_bytes_get try_bytes_slice try_bytes_to_utf8
try_code_point_to_text try_decimal_text_to_int try_decimal_text_to_int128
try_decimal_text_to_uint128 try_decimal_text_to_uint256 try_decimal_text_to_uint64
try_float_to_int try_i64_from_be try_i64_from_le try_json_decode try_json_get_int
try_json_get_text try_portable_path_join try_portable_path_leaf try_portable_path_parent
try_store_read try_tcp_exchange try_text_char_at try_text_scalar_at try_text_scalar_slice
try_text_scalar_slice_utf8 try_u64_from_be try_u64_from_le try_u64_from_uleb128 try_vec_get
type u64_to_be u64_to_le u64_to_uleb128 u64_wrapping_add u64_wrapping_mul u64_wrapping_sub
uint uint128 uint128_to_decimal_text uint16 uint256 uint256_to_decimal_text uint32 uint64
uint64_to_decimal_text uint8 unsafe vec_get vec_len vec_new vec_push vec_set vector_get
vector_len vector_new vector_push vector_set vector_truncate void where while wrapping_add
wrapping_mul wrapping_sub
""".split())


def ir5_name_ok(name,function):
    return (re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}",name) is not None
            and name not in IR5_RESERVED and (function or name!="main"))


def target_ir5(lines,name):
    """Only direct two-argument div/rem, with other narrow leaf declarations."""
    i, prev, count, result, has_main, has_divrem=1,"",0,None,False,False
    while i<len(lines):
        h=lines[i].split(" "); i+=1
        require(4<=len(h)<=20 and h[0]=="fn","invalid IR5 function header")
        params=h[4:]
        count+=1
        require(count<=128 and h[1]>prev and len(params)==len(set(params))
                and ir5_name_ok(h[1],True) and all(ir5_name_ok(x,False) for x in params),
                "invalid IR5 function or parameter names")
        prev=h[1]
        if h[1]=="main":
            has_main=True
            require(not params,"main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}",n) for n in h[2:4]),"invalid IR5 source span")
        span=list(map(int,h[2:4]))
        require(span[0]<span[1]<=65536,"invalid IR5 source span")
        body=[]
        while i<len(lines) and lines[i]!="end":
            body.append(lines[i]); i+=1
            require(len(body)<=3,"IR profile: IR5 body outside direct leaf subset")
        require(i<len(lines),"unterminated IR5 function")
        i+=1
        expr=None
        if len(params)==2 and len(body)==3 and body[:2]==["arg 0","arg 1"]:
            if body[2] in ("div","rem","add","sub","mul"):
                expr=(body[2],0,1)
                has_divrem |= body[2] in ("div","rem")
        elif len(params)==1 and body==["arg 0","neg"]:
            expr=("neg",0)
        if expr is None:
            m=re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",body[0]) if len(body)==1 else None
            require(m and len(params)<=7,"IR profile: IR5 body outside direct leaf subset")
            n=int(m[2])
            require(0<=n<len(params) if m[1]=="arg" else -(1<<63)<=n<(1<<63),
                    "invalid IR5 plain leaf operand")
            expr=(m[1],n if m[1]=="arg" else n & MASK)
        if h[1]==name:
            require(expr[0] in ("div","rem"),"IR profile: selected IR5 leaf is not direct div/rem")
            result=len(params),expr,span
    require(has_main and has_divrem and result,"missing main or selected direct IR5 div/rem")
    return result


def target_ir6(lines,name):
    """Admit only direct bitwise and plain leaves; certify a selected bitwise leaf."""
    i, prev, count, result, has_main, has_bitwise=1,"",0,None,False,False
    while i<len(lines):
        h=lines[i].split(" "); i+=1
        require(4<=len(h)<=20 and h[0]=="fn","invalid IR6 function header")
        params=h[4:]
        count+=1
        require(count<=128 and h[1]>prev and len(params)==len(set(params))
                and ir5_name_ok(h[1],True) and all(ir5_name_ok(x,False) for x in params),
                "invalid IR6 function or parameter names")
        prev=h[1]
        if h[1]=="main":
            has_main=True
            require(not params,"main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}",n) for n in h[2:4]),"invalid IR6 source span")
        span=list(map(int,h[2:4]))
        require(span[0]<span[1]<=MAX_SOURCE,"invalid IR6 source span")
        body=[]
        while i<len(lines) and lines[i]!="end":
            body.append(lines[i]); i+=1
            require(len(body)<=3,"IR profile: IR6 body outside direct bitwise leaf subset")
        require(i<len(lines),"unterminated IR6 function")
        i+=1
        expr=None
        if len(params)==2 and len(body)==3 and body[:2]==["arg 0","arg 1"]:
            if body[2] in ("bitand","bitor","bitxor"):
                expr=(body[2],0,1)
        elif len(params)==1 and body==["arg 0","bitnot"]:
            expr=("bitnot",0)
        if expr is not None:
            has_bitwise=True
        else:
            m=re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",body[0]) if len(body)==1 else None
            require(m and len(params)<=7,"IR profile: IR6 body outside direct bitwise leaf subset")
            n=int(m[2])
            require(0<=n<len(params) if m[1]=="arg" else -(1<<63)<=n<(1<<63),"invalid IR6 plain leaf operand")
        if h[1]==name:
            require(expr is not None,"IR profile: selected IR6 function is not direct bitwise")
            result=len(params),expr,span
    require(has_main and has_bitwise and result,"missing main or selected direct IR6 bitwise function")
    return result


def target_ir7(lines,name):
    """IR7 direct two-argument shift and plain leaves only.

    The selected leaf must be a shift. Even if another function is plain,
    it is not certified by this profile. Compound programs are refused.
    """
    i,prev,count,result,has_main,has_shift=1,"",0,None,False,False
    while i<len(lines):
        h=lines[i].split(" "); i+=1
        require(4<=len(h)<=20 and h[0]=="fn","invalid IR7 function header")
        params=h[4:]
        count+=1
        require(count<=128 and h[1]>prev and len(params)==len(set(params))
                and ir5_name_ok(h[1],True) and all(ir5_name_ok(x,False) for x in params),
                "invalid IR7 function or parameter names")
        prev=h[1]
        if h[1]=="main":
            has_main=True
            require(not params,"main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}",n) for n in h[2:4]),
                "invalid IR7 source span")
        span=list(map(int,h[2:4]))
        require(span[0]<span[1]<=MAX_SOURCE,"invalid IR7 source span")
        body=[]
        while i<len(lines) and lines[i]!="end":
            body.append(lines[i]); i+=1
            require(len(body)<=3,"IR profile: IR7 body outside direct shift leaf subset")
        require(i<len(lines),"unterminated IR7 function")
        i+=1
        expr=None
        if len(params)==2 and len(body)==3 and body[:2]==["arg 0","arg 1"] and body[2] in ("shl","shr"):
            expr=(body[2],0,1)
            has_shift=True
        else:
            m=re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",body[0]) if len(body)==1 else None
            require(m and len(params)<=7,"IR profile: IR7 body outside direct shift leaf subset")
            n=int(m[2])
            require(0<=n<len(params) if m[1]=="arg" else -(1<<63)<=n<(1<<63),
                    "invalid IR7 plain leaf operand")
        if h[1]==name:
            require(expr is not None,"IR profile: selected IR7 function is not direct shift")
            result=len(params),expr,span
    require(has_main and has_shift and result,"missing main or selected direct IR7 shift function")
    return result


def bit_table(count,index):
    # Table bit n corresponds to input tuple whose kth value is (n>>k)&1.
    return sum(1<<n for n in range(1<<count) if (n>>index)&1)


def target_ir6_compose(lines,name):
    """Admit bounded pure bitwise trees or plain leaves; selected tree has >=2 ops."""
    i,prev,fn_count,result,has_main=1,"",0,None,False
    while i<len(lines):
        h=lines[i].split(" "); i+=1
        require(4<=len(h)<=20 and h[0]=="fn","invalid IR6 composition function header")
        params=h[4:]
        fn_count+=1
        require(fn_count<=128 and h[1]>prev and len(params)==len(set(params))
                and ir5_name_ok(h[1],True) and all(ir5_name_ok(x,False) for x in params),
                "invalid IR6 composition names")
        prev=h[1]
        if h[1]=="main":
            has_main=True
            require(not params,"main has parameters")
        require(all(re.fullmatch(r"0|[1-9][0-9]{0,4}",n) for n in h[2:4]),
                "invalid IR6 composition source span")
        span=list(map(int,h[2:4]))
        require(span[0]<span[1]<=MAX_SOURCE,"invalid IR6 composition source span")
        body=[]
        while i<len(lines) and lines[i]!="end":
            body.append(lines[i]); i+=1
            require(len(body)<=17,"IR profile: IR6 composition row limit")
        require(i<len(lines),"unterminated IR6 composition")
        i+=1
        argc=len(params)
        if len(body)==1:
            m=re.fullmatch(r"(arg|const) (0|-?[1-9][0-9]{0,18})",body[0])
            require(m and argc<=7,"IR profile: invalid plain leaf in IR6 composition module")
            n=int(m[2])
            require(0<=n<argc if m[1]=="arg" else -(1<<63)<=n<(1<<63),
                    "invalid plain leaf operand")
            require(h[1]!=name,"IR profile: selected IR6 composition needs at least two operations")
            continue
        require(1<=argc<=3,"IR profile: IR6 composition arity outside one to three")
        mask=(1<<(1<<argc))-1
        stack=[]
        ops=0
        for row in body:
            arg=re.fullmatch(r"arg ([0-2])",row)
            if arg:
                index=int(arg[1])
                require(index<argc,"invalid IR6 composition argument index")
                stack.append(bit_table(argc,index))
            elif row=="bitnot":
                require(stack,"IR6 composition stack underflow")
                stack[-1]^=mask
                ops+=1
            elif row in ("bitand","bitor","bitxor"):
                require(len(stack)>=2,"IR6 composition stack underflow")
                b,a=stack.pop(),stack.pop()
                stack.append(a&b if row=="bitand" else a|b if row=="bitor" else a^b)
                ops+=1
            else:
                raise Unknown("IR profile: unsupported IR6 composition instruction")
            require(ops<=8,"IR profile: IR6 composition operation limit")
        require(len(stack)==1 and ops>0,"invalid IR6 composition expression")
        if h[1]==name:
            require(ops>=2,"IR profile: selected IR6 composition needs at least two operations")
            result=argc,("bit-table",stack[0]),span
    require(has_main and result,"missing main or selected supported IR6 composition")
    return result


def verify_bit_table(code,count,expected):
    """Independently interpret full unshifted ARM64 logical instructions as truth tables."""
    require(1<=count<=3 and len(expected)==2,"unsupported IR6 truth table signature")
    mask=(1<<(1<<count))-1
    want=expected[1]
    require(type(want) is int and 0<=want<=mask,"invalid expected truth table")
    require(0<len(code)<=128 and len(code)%4==0,"IR6 composition machine size outside profile")
    regs={i:bit_table(count,i) for i in range(count)}
    # The output pointer is never a truth-table operand and may not be modified.
    out_reg=count
    stored=False
    def read(r,offset):
        require(r==31 or r in regs,"unknown or non-value logical operand",offset)
        return 0 if r==31 else regs[r]
    for off in range(0,len(code),4):
        word,=unpack("I",code,off)
        rd=word&31
        if word==0xd65f03c0:  # RET X30, exact final instruction
            require(off+4==len(code) and stored and regs.get(0)==0,
                    "return before complete output/status proof or trailing code",off)
            return len(code)
        if word & 0xffc00000 == 0xf9000000:  # STR Xt,[Xn,imm12*8]
            rn=(word>>5)&31
            require(rn==out_reg and ((word>>10)&4095)==0 and not stored,
                    "unexpected output address or duplicate store",off)
            require(read(rd,off)==want,"stored truth table differs from IR6",off)
            stored=True
            continue
        require(rd<=15 and rd!=out_reg,"writes outside permitted volatile values or to output pointer",off)
        if word==0x2a1f03e0:  # exactly MOV W0,WZR (zero-extends full X0)
            regs[0]=0
            continue
        # sf=1, fixed logical shifted-register opcode, shift=LSL #0,
        # imm6=0. opc=0/1/2 selects AND/ORR/EOR; N=1 inverts Rm
        # (BIC/ORN/EON). ANDS/BICS, 32-bit and shifts are rejected.
        require(word & 0x9fc0fc00 == 0x8a000000,
                "instruction outside unshifted 64-bit logical profile",off)
        opc=(word>>29)&3
        require(opc<3,"flag-setting logical instruction outside profile",off)
        a=read((word>>5)&31,off)
        b=read((word>>16)&31,off)
        if (word>>21)&1:
            b^=mask
        regs[rd]=a&b if opc==0 else a|b if opc==1 else a^b
    raise Unknown("missing final RET in IR6 composition")

def verify_bitwise(code,count,expected):
    # Every instruction is matched, including the complete store and RET.
    # Bitwise ops are total on every i64 bit pattern; no checked arithmetic,
    # flags, conditional branch, or implicit memory access occurs.
    patterns={
        ("bitand",0,1):(2,0x8a010008,0xf9000048),  # AND X8,X0,X1
        ("bitor",0,1):(2,0xaa010008,0xf9000048),   # ORR X8,X0,X1
        ("bitxor",0,1):(2,0xca010008,0xf9000048),  # EOR X8,X0,X1
        ("bitnot",0):(1,0xaa2003e8,0xf9000028),   # ORN X8,XZR,X0 (MVN)
    }
    spec=patterns.get(expected)
    require(spec is not None and count==spec[0],"unsupported IR6 bitwise expression")
    pattern=(spec[1],0x2a1f03e0,spec[2],0xd65f03c0)  # MOV W0,WZR; STR; RET X30
    require(len(code)==4*len(pattern),"IR6 symbol size differs from complete template")
    for i,word in enumerate(pattern):
        offset=4*i
        actual,=unpack("I",code,offset)
        require(actual==word,
                "IR6 template mismatch: expected 0x%08x, got 0x%08x"%(word,actual),offset)
    return 4*len(pattern)


def verify_divrem(code,count,expected):
    require(count==2 and expected in (("div",0,1),("rem",0,1)),
            "unsupported IR5 checked expression")
    # X9=MIN; X8 preserves dividend X0. CMP X0,X9 sets Z iff MIN;
    # MOV W0,#1 preserves flags. CCMN X1,#1,#0,EQ sets flags from
    # X1+1 when dividend==MIN, otherwise sets NZCV=0000; Z is
    # therefore true iff (MIN,-1). CSET W9,EQ saves overflow bit.
    # CBZ X1 and CBNZ W9 both jump directly to the final RET,
    # leaving W0=1 and doing no store for zero and overflow.
    shared=(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9)
    if expected[0]=="div":
        # CBZ +20 and CBNZ +16 both target byte 44. SDIV rounds
        # toward zero; it is reached only for representable quotients.
        # MOV W0,WZR sets success status; STR X8,[X2] then RET.
        pattern=shared+(0xb40000a1,0x35000089,0x9ac10d08,0x2a1f03e0,
                        0xf9000048,0xd65f03c0)
    else:
        # CBZ +24 and CBNZ +20 both target byte 48. SDIV X9 computes
        # the same truncating quotient q, and MSUB X8,X9,X1,X8
        # computes a-q*b modulo 2**64. Exact remainder has |r|<|b|
        # and sign of a (or zero), hence fits i64 for every admitted
        # pair. Its modular representation is the exact result bits.
        pattern=shared+(0xb40000c1,0x350000a9,0x9ac10d09,0x2a1f03e0,
                        0x9b01a128,0xf9000048,0xd65f03c0)
    # No extra code accepted in either symbol interval. X1/X2,
    # X30/SP/callee-preserved registers unchanged; only the output
    # pointer is written on success. Original flags irrelevant.
    require(len(code)==4*len(pattern),"IR5 symbol size differs from complete template")
    for i,word in enumerate(pattern):
        offset=4*i
        actual,=unpack("I",code,offset)
        require(actual==word,
                "IR5 template mismatch: expected 0x%08x, got 0x%08x"%(word,actual),offset)
    return 4*len(pattern)


def verify_shift(code,count,expected):
    require(count==2 and expected in (("shl",0,1),("shr",0,1)),
            "unsupported IR7 checked shift")
    if expected[0]=="shl":
        # CMP X1,#63; B.HI +20 -> failure at +24. Unsigned count
        # comparison rejects negative signed counts as well as >=64.
        # LSLV computes low 64 bits, ASRV inverts on the signed domain.
        # CMP X9,X0; B.EQ +12 -> success at +32 only if result
        # round-trips. This is equivalent to signed multiplication
        # representability (see proof-shifts.md). Failure returns W0=1
        # without touching [X2]; success returns W0=0 and stores once.
        pattern=(0xf100fc3f,0x540000a8,0x9ac12008,0x9ac12909,
                 0xeb00013f,0x54000060,0x52800020,0xd65f03c0,
                 0x2a1f03e0,0xf9000048,0xd65f03c0)
    else:
        # CMP X1,#64; B.LO +12 -> success at +16. Same unsigned
        # bound; invalid count returns 1 without a store. MOV X8,X0
        # preserves argument, MOV W0,WZR sets success status; ASRV
        # performs arithmetic right shift, then STR X8,[X2] and RET.
        pattern=(0xf101003f,0x54000063,0x52800020,0xd65f03c0,
                 0xaa0003e8,0x2a1f03e0,0x9ac12908,0xf9000048,
                 0xd65f03c0)
    require(len(code)==4*len(pattern),"IR7 symbol size differs from complete template")
    for i,word in enumerate(pattern):
        offset=4*i
        actual,=unpack("I",code,offset)
        require(actual==word,
                "IR7 template mismatch: expected 0x%08x, got 0x%08x"%(word,actual),offset)
    return 4*len(pattern)


def verify_select(code,count,expected):
    require(count==2,"conditional requires two direct i64 arguments")
    # CMP X0,X1 = SUBS XZR,X0,X1, whose N/V/Z determine the signed
    # relation for every 64-bit input pair, including subtraction wraparound.
    # CSEL X8,X0,X1 preserves full selected 64-bit operand. CSET W8
    # writes 0/1 and architecturally zero-extends to X8. MOV W0,WZR
    # does not disturb flags; only X0/X8/NZCV and output memory may change.
    patterns={
        ("select-args","lt"):(0xeb01001f,0x9a81b008,0x2a1f03e0,0xf9000048,0xd65f03c0),
        ("select-args","gt"):(0xeb01001f,0x9a81c008,0x2a1f03e0,0xf9000048,0xd65f03c0),
        ("select-bool","eq"):(0xeb01001f,0x2a1f03e0,0x1a9f17e8,0xf9000048,0xd65f03c0),
        ("select-bool","lt"):(0xeb01001f,0x2a1f03e0,0x1a9fa7e8,0xf9000048,0xd65f03c0),
    }
    pattern=patterns.get(expected)
    require(pattern is not None,"unsupported conditional template")
    for i,word in enumerate(pattern):
        offset=4*i
        require(offset+4<=len(code),"conditional path truncated",offset)
        actual,=unpack("I",code,offset)
        require(actual==word,
                "conditional template mismatch: expected 0x%08x, got 0x%08x"%(word,actual),offset)
    return 4*len(pattern)


def verify_checked_binary(code, count, expected):
    # This is intentionally a complete, exact control-flow template, not
    # a search for selected instruction bytes in a potentially unsafe body.
    require((count==2 and expected in (("add",0,1),("sub",0,1),("mul",0,1)))
            or (count==1 and expected==("neg",0)), "unsupported checked expression")
    # ADDS/SUBS X8,X0,X1 (64-bit): low 64 bits result, V set iff signed
    # mathematical result out of [-2**63, 2**63-1]. B.VC branches exactly
    # to offset 16 when V==0. V==1 path writes only W0=1 then returns.
    # V==0 path sets W0=0, stores X8 at unmodified X2, returns.
    # No other registers or memory touched apart from volatile flags/X8/X0.
    # AAPCS64 does not preserve NZCV across ordinary function boundaries.
    if expected[0]=="neg":
        # NEGS X8,X0 = SUBS X8,XZR,X0. V=1 iff x0==INT64_MIN.
        # Same two paths as SUB, but the output address is X1.
        pattern=(0xeb0003e8,0x54000067,0x52800020,0xd65f03c0,
                 0x2a1f03e0,0xf9000028,0xd65f03c0)
    elif expected[0]=="mul":
        # MUL X8,X0,X1 and SMULH X9,X0,X1 are the low and high
        # halves of the exact signed 128-bit product respectively.
        # CMP X9,X8,ASR #63: Z iff high half equals sign-extension
        # of low half, precisely the signed 64-bit representability test.
        # B.EQ from byte 12 to byte 24; otherwise no-store status 1.
        # Only X0/X8/X9, NZCV and success output may change.
        pattern=(0x9b017c08,0x9b417c09,0xeb88fd3f,0x54000060,
                 0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)
    else:
        arithmetic=0xab010008 if expected[0]=="add" else 0xeb010008
        pattern=(arithmetic,0x54000067,0x52800020,0xd65f03c0,
                 0x2a1f03e0,0xf9000048,0xd65f03c0)
    for i,word in enumerate(pattern):
        offset=4*i
        require(offset+4<=len(code), "checked arithmetic path truncated",offset)
        actual,=unpack("I",code,offset)
        require(actual==word,
                "checked arithmetic path mismatch: expected 0x%08x, got 0x%08x"%(word,actual),offset)
    return 4*len(pattern)


def verify(code, count, expected):
    if expected[0]=="bit-table":
        return verify_bit_table(code,count,expected)
    if expected[0] in ("bitand","bitor","bitxor","bitnot"):
        return verify_bitwise(code,count,expected)
    if expected[0] in ("div","rem"):
        return verify_divrem(code,count,expected)
    if expected[0] in ("shl","shr"):
        return verify_shift(code,count,expected)
    if expected[0] in ("select-args","select-bool"):
        return verify_select(code,count,expected)
    if expected[0] in ("add","sub","neg","mul"):
        return verify_checked_binary(code,count,expected)
    regs = {i:("arg",i) for i in range(count)}
    regs[count] = ("out",)
    store = None
    def read(r):
        return ("const",0) if r==31 else regs.get(r)
    for off in range(0, min(len(code), 128), 4):
        w, = unpack("I", code, off)
        rd = w & 31
        if w == 0xd65f03c0:  # RET X30; no other return register allowed
            require(store is not None, "return before output written", off)
            require(store[0] == expected, "stored value not proven equal to DURIR result", store[1])
            require(read(0) is not None and read(0)[0]=="const" and read(0)[1] & 0xffffffff == 0,
                    "success status not established", off)
            return off+4
        if w & 0xffc00000 == 0xf9000000:  # STR Xt,[Xn,#imm12*8]
            rn=(w>>5)&31
            require(read(rn)==("out",) and (w>>10)&4095==0 and store is None,
                    "unexpected memory address or duplicate store", off)
            require(read(rd) is not None and read(rd)[0] in ("arg","const"), "unproven store data", off)
            store=(read(rd), off)
            continue
        require(rd<=15, "writes outside allowed volatile registers x0..x15", off)
        if w == 0x2a1f03e0:  # MOV W0,WZR
            value=("const",0)
        elif w & 0xffe0ffe0 == 0xaa0003e0:  # MOV Xd,Xm = ORR Xd,XZR,Xm
            value=read((w>>16)&31)
            require(value is not None, "unknown MOV source", off)
        elif w & 0x7f800000 in (0x52800000,0x12800000,0x72800000):  # MOVZ/N/K
            width=64 if w>>31 else 32
            shift=16*((w>>21)&3)
            require(shift<width, "invalid wide move shift", off)
            imm=(w>>5)&65535
            opc=(w>>29)&3
            if opc==2:
                val=imm<<shift
            elif opc==0:
                val=~(imm<<shift)
            else:
                prev=read(rd)
                require(prev is not None and prev[0]=="const", "unknown wide move operand", off)
                val=(prev[1]&~(65535<<shift)) | (imm<<shift)
            value=("const", val & ((1<<width)-1))
        else:
            raise Unknown("instruction outside proof profile: 0x%08x"%w,off)
        regs[rd]=value
    raise Unknown("missing RET within function/proof bound")


def result_base(name):
    return {"profile":PROFILE, "scope":"DURIR to object function, not source lowering, linker or full program",
            "symbol":"_dur3_"+name, "status":"UNVERIFIED"}


def check(ir, obj, name, source=None):
    digest=lambda b:hashlib.sha256(b).hexdigest()
    r=result_base(name)
    base=None
    try:
        # Apply resource bounds before even hashing in-memory input.
        require(len(ir) <= MAX_IR, "IR exceeds size limit")
        require(len(obj) <= MAX_OBJECT, "object exceeds size limit")
        require(source is None or len(source) <= MAX_SOURCE, "source exceeds size limit")
        r.update(ir_sha256=digest(ir),object_sha256=digest(obj))
        if source is not None:
            r["source_sha256"]=digest(source)
        if ir.startswith(b"DURIR 7 i64-checked\n"):
            r["profile"]=PROFILE_IR7
        elif ir.startswith(b"DURIR 6 i64-checked\n"):
            r["profile"]=PROFILE_IR6
        count, expected, span = target(ir,name)
        if expected[0]=="bit-table":
            r["profile"]=PROFILE_IR6_COMPOSE
        r["source_span"]=span
        if source is not None:
            require(span[1] <= len(source), "source span exceeds supplied source")
        code,base=function_bytes(obj,name)
        size=verify(code,count,expected)
        r.update(status="VERIFIED_LEAF", object_offset=base, checked_bytes=size,
                 proof_kind=("-".join(expected) if expected[0] in ("select-args","select-bool")
                             else "checked-"+expected[0] if expected[0] in ("add","sub","neg","mul","div","rem","shl","shr")
                             else "total-"+expected[0] if expected[0] in ("bitand","bitor","bitxor","bitnot")
                             else "bitwise-truth-table" if expected[0]=="bit-table"
                             else "copy-or-constant"))
    except (Unknown,UnicodeError) as e:
        r["reason"]=str(e)
        if getattr(e,'offset',None) is not None:
            r["instruction_offset"]=e.offset
            r["object_offset"]=base+e.offset
    return r


def read_bounded(path, limit, label):
    # Refuse non-regular input. O_NONBLOCK avoids blocking opening FIFOs;
    # fstat applies to the actual opened handle, not a racy pathname check.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode), label+" must be a regular file")
        require(st.st_size <= limit, label+" exceeds size limit")
        data=f.read(limit+1)
        require(len(data) <= limit, label+" exceeds size limit")
        return data


def check_files(ir_path, object_path, name, source_path=None):
    try:
        return check(read_bounded(ir_path, MAX_IR, "IR"),
                     read_bounded(object_path, MAX_OBJECT, "object"),name,
                     read_bounded(source_path, MAX_SOURCE, "source") if source_path is not None else None)
    except (OSError, Unknown) as e:
        r=result_base(name)
        r["reason"]=str(e)
        return r


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("ir",type=Path); p.add_argument("object",type=Path); p.add_argument("function")
    p.add_argument("--source",type=Path)
    a=p.parse_args()
    result=check_files(a.ir,a.object,a.function,a.source)
    print(json.dumps(result,sort_keys=True)); sys.exit(0 if result["status"]=="VERIFIED_LEAF" else 2)
