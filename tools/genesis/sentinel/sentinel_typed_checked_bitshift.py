"""Phase74 actual LLVM19 signed checked shifts composed with pure total bitwise operations."""
import sentinel_typed_checked_shift_comp as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-bitshift-macho-arm64-v1",X64:"dur3-l5-ir8-bitshift-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 AND/OR/XOR before or after checked SHL/arithmetic SHR, twelve three-input shapes. "
       "Exact decoded full count, reverse-shift overflow, logical operand and output pointer provenance. "
       "Pure total bitwise evaluation may be skipped on invalid-count no-store paths; no VM fuel/trace equivalence. "
       "Valid return address/stack and writable aligned 8-byte output disjoint from code and live stack. "
       "Invalid count and overflow both status1/no-store. Not linked code, unwind semantics, native ARM execution, "
       "other symbols, source correctness or whole-program proof.")
KINDS={}
ARM_CODES={}
X64_CODES={}
for name,op,armop,xop in (("and","bitand",0x8a000000,"21"),("or","bitor",0xaa000000,"09"),("xor","bitxor",0xca000000,"31")):
    KINDS.update({name+"shl":(op,"shl"),name+"shr":(op,"shr"),"shl"+name:("shl",op),"shr"+name:("shr",op)})
    ARM_CODES.update({
        name+"shl":(0xf100fc5f,0x540000c8,armop|0x10009,0x9ac22128,0x9ac2290a,0xeb09015f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0),
        name+"shr":(0xf101005f,0x54000063,0x52800020,0xd65f03c0,0xaa0003e8,0x2a1f03e0,armop|0x10108,0x9ac22908,0xf9000068,0xd65f03c0),
        "shl"+name:(0xf100fc3f,0x540000a8,0x9ac12008,0x9ac12909,0xeb00013f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,armop|0x20108,0xf9000068,0xd65f03c0),
        "shr"+name:(0xf101003f,0x54000063,0x52800020,0xd65f03c0,0xaa0003e8,0x2a1f03e0,0x9ac12908,armop|0x20108,0xf9000068,0xd65f03c0)})
    X64_CODES.update({
        name+"shl":bytes.fromhex(f"48 83 fa 3f 77 1a 48 89 c8 48 89 d1 48 {xop} f7 48 89 fa 48 d3 e2 48 89 d6 48 d3 fe 48 39 fe 74 06 b8 01 00 00 00 c3 48 89 10 31 c0 c3"),
        name+"shr":bytes.fromhex(f"48 83 fa 3f 76 06 b8 01 00 00 00 c3 48 89 c8 48 {xop} f7 89 d1 48 d3 ff 48 89 38 31 c0 c3"),
        "shl"+name:bytes.fromhex(f"48 83 fe 3f 77 17 48 89 c8 48 89 f1 48 89 fe 48 d3 e6 49 89 f0 49 d3 f8 49 39 f8 74 06 b8 01 00 00 00 c3 48 {xop} d6 48 89 30 31 c0 c3"),
        "shr"+name:bytes.fromhex(f"48 83 fe 3f 76 06 b8 01 00 00 00 c3 48 89 c8 89 f1 48 d3 ff 48 {xop} d7 48 89 38 31 c0 c3")})
def parse_module(ir,name,target):return shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE)
