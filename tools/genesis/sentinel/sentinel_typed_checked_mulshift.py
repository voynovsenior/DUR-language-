"""Phase75 actual LLVM19 signed checked multiply/shift ordered compositions."""
import sentinel_typed_checked_shift_comp as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-mulshift-macho-arm64-v1",X64:"dur3-l5-ir8-mulshift-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 (a*b)<<c, (a*b)>>c, (a<<b)*c, (a>>b)*c. "
       "Exact decoded same-operand signed high/low product comparison (ARM) or signed IMUL overflow (x64), "
       "full count guard and reverse-shift overflow, exact ordered checked paths and original ABI output pointer. "
       "Multiply uses ISA signed full product semantics as a premise, not bit-blasted nonlinear equivalence. "
       "Valid return address/stack and writable aligned 8-byte output disjoint from code and live stack. "
       "Invalid count and overflow both status1/no-store. Not linked code, unwind semantics, native ARM execution, "
       "other symbols, source correctness, VM fuel/trace or whole-program proof.")
KINDS={"mulshl":("mul","shl"),"mulshr":("mul","shr"),"shlmul":("shl","mul"),"shrmul":("shr","mul")}
ARM_CODES={
    "mulshl":(0x9b017c08,0x9b417c09,0xeb88fd3f,0x540000e1,0xf100fc5f,0x540000a8,0x9ac22109,0x9ac2292a,0xeb08015f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000069,0xd65f03c0),
    "mulshr":(0x9b017c08,0x9b417c09,0xeb88fd3f,0x54000061,0xf101005f,0x54000063,0x52800020,0xd65f03c0,0x9ac22908,0x2a1f03e0,0xf9000068,0xd65f03c0),
    "shlmul":(0xf100fc3f,0x54000128,0x9ac12009,0x9ac12928,0xeb00011f,0x540000a1,0x9b027d28,0x9b427d29,0xeb88fd3f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0),
    "shrmul":(0xf100fc3f,0x540000c8,0x9ac12809,0x9b027d28,0x9b427d29,0xeb88fd3f,0x54000060,0x52800020,0xd65f03c0,0x2a1f03e0,0xf9000068,0xd65f03c0)}
X64_CODES={k:bytes.fromhex(v) for k,v in {
    "mulshl":"48 0f af fe 70 1c 48 83 fa 3f 77 16 48 89 f8 48 89 ce 89 d1 48 d3 e0 49 89 c0 49 d3 f8 49 39 f8 74 06 b8 01 00 00 00 c3 48 89 06 31 c0 c3",
    "mulshr":"48 0f af fe 70 06 48 83 fa 3f 76 06 b8 01 00 00 00 c3 48 89 c8 89 d1 48 d3 ff 48 89 38 31 c0 c3",
    "shlmul":"48 83 fe 3f 77 1d 48 89 c8 48 89 f1 48 89 fe 48 d3 e6 49 89 f0 49 d3 f8 49 39 f8 75 06 48 0f af f2 71 06 b8 01 00 00 00 c3 48 89 30 31 c0 c3",
    "shrmul":"48 83 fe 3f 77 0e 48 89 c8 89 f1 48 d3 ff 48 0f af fa 71 06 b8 01 00 00 00 c3 48 89 38 31 c0 c3"}.items()}
def parse_module(ir,name,target):return shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE)
