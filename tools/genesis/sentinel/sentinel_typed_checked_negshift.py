"""Phase76 actual LLVM19 signed checked unary negation and binary shifts."""
import sentinel_typed_checked_shift_comp as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-negshift-macho-arm64-v1",X64:"dur3-l5-ir8-negshift-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 (-a)<<b, (-a)>>b, -(a<<b), -(a>>b). "
       "Exact decoded checked NEG/NEGS signed overflow, full count guard and reverse-shift overflow, exact ordered "
       "checked paths and original two-input ABI output pointer/status provenance. Valid return address/stack "
       "and writable aligned 8-byte output disjoint from code and live stack. Invalid count and overflow both "
       "status1/no-store. Not linked code, unwind semantics, native ARM execution, other symbols, "
       "source correctness, VM fuel/trace or whole-program proof.")
KINDS={"negshl":("neg","shl"),"negshr":("neg","shr"),"shlneg":("shl","neg"),"shrneg":("shr","neg")}
ARM_CODES={
    "negshl":(0xeb0003e8,0x540000e6,0xf100fc3f,0x540000a8,0x9ac12109,0x9ac1292a,0xeb08015f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000049,0xd65f03c0),
    "negshr":(0xeb0003e8,0x54000066,0xf101003f,0x54000063,0x52800020,0xd65f03c0,0x9ac12908,0x2a1f03e0,0xf9000048,0xd65f03c0),
    "shlneg":(0xf100fc3f,0x540000e8,0x9ac12008,0x9ac12909,0xeb00013f,0x54000061,0xeb0803e8,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0),
    "shrneg":(0xf100fc3f,0x54000088,0x9ac12808,0xeb0803e8,0x54000067,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000048,0xd65f03c0)}
X64_CODES={k:bytes.fromhex(v) for k,v in {
    "negshl":"48 f7 df 70 19 48 83 fe 3f 77 13 48 89 f8 89 f1 48 d3 e0 49 89 c0 49 d3 f8 49 39 f8 74 06 b8 01 00 00 00 c3 48 89 02 31 c0 c3",
    "negshr":"48 f7 df 70 06 48 83 fe 3f 76 06 b8 01 00 00 00 c3 89 f1 48 d3 ff 48 89 3a 31 c0 c3",
    "shlneg":"48 83 fe 3f 77 19 48 89 f1 48 89 f8 48 d3 e0 48 89 c6 48 d3 fe 48 39 fe 75 05 48 f7 d8 71 06 b8 01 00 00 00 c3 48 89 02 31 c0 c3",
    "shrneg":"48 83 fe 3f 77 0a 89 f1 48 d3 ff 48 f7 df 71 06 b8 01 00 00 00 c3 48 89 3a 31 c0 c3"}.items()}
def parse_module(ir,name,target):return shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES,2)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE,2)
