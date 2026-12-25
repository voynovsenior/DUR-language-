"""Phase78 actual LLVM19 signed checked remainder/shift ordered compositions."""
import sentinel_typed_checked_divshift as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-remshift-macho-arm64-v1",X64:"dur3-l5-ir8-remshift-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 (a%b)<<c, (a%b)>>c, (a<<b)%c, (a>>b)%c. "
       "Exact decoded zero-divisor and MIN/-1 guards, signed SDIV/MSUB same dividend/quotient/divisor or sign-extended IDIV remainder, "
       "full count and reverse-shift guards, ordered first faults, exact result and ABI pointer/status. "
       "Safely guarded pure remainder may be delayed past a count guard; no VM trace/fuel equivalence. "
       "ISA signed quotient/remainder semantics are explicit premises. Valid stack/return and writable aligned "
       "output disjoint from code and live stack. Faults share status1/no-store. Not linked code, unwind semantics, "
       "native ARM execution, source correctness, other symbols or whole-program proof.")
KINDS={"remshl":("rem","shl"),"remshr":("rem","shr"),"shlrem":("shl","rem"),"shrrem":("shr","rem")}
ARM_CODES={
 "remshl":(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9,0xb4000181,0x37000169,0xf100fc5f,0x54000128,0x9ac10d09,0x9b01a129,0x9ac22128,0x9ac2290a,0xeb09015f,0x54000061,0x2a1f03e0,0xf9000068,0xd65f03c0),
 "remshr":(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9,0xb4000121,0x37000109,0xf101005f,0x540000c2,0x9ac10d09,0x2a1f03e0,0x9b01a128,0x9ac22908,0xf9000068,0xd65f03c0),
 "shlrem":(0xf100fc3f,0x54000069,0x52800020,0xd65f03c0,0x9ac12008,0x9ac12909,0xeb00013f,0x54000060,0x52800020,0xd65f03c0,0xd2f00009,0x52800020,0xeb09011f,0xba410840,0x1a9f17e9,0xb40000c2,0x350000a9,0x9ac20d09,0x2a1f03e0,0x9b02a128,0xf9000068,0xd65f03c0),
 "shrrem":(0xf100fc3f,0x54000069,0x52800020,0xd65f03c0,0x9ac12808,0xd2f00009,0x52800020,0xeb09011f,0xba410840,0x1a9f17e9,0xb40000c2,0x350000a9,0x9ac20d09,0x2a1f03e0,0x9b02a128,0xf9000068,0xd65f03c0)}
X64_CODES={k:bytes.fromhex(v) for k,v in {
 "remshl":"49 89 d0 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 48 09 c2 0f 94 c0 48 85 f6 74 29 84 c0 75 25 48 89 f8 48 99 48 f7 fe 49 83 f8 3f 77 17 48 89 d0 48 89 ce 44 89 c1 48 d3 e0 48 89 c7 48 d3 ff 48 39 d7 74 06 b8 01 00 00 00 c3 48 89 06 31 c0 c3",
 "remshr":"49 89 d0 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 48 09 c2 0f 94 c0 48 85 f6 74 12 84 c0 75 0e 48 89 f8 48 99 48 f7 fe 49 83 f8 3f 76 06 b8 01 00 00 00 c3 48 89 c8 44 89 c1 48 d3 fa 48 89 10 31 c0 c3",
 "shlrem":"48 83 fe 3f 77 17 49 89 c8 48 89 f1 48 89 f8 48 d3 e0 48 89 c6 48 d3 fe 48 39 fe 74 06 b8 01 00 00 00 c3 48 b9 00 00 00 00 00 00 00 80 48 31 c1 48 89 d6 48 f7 d6 48 09 ce 0f 94 c1 48 85 d2 74 dc 84 c9 75 d8 48 89 d1 48 99 48 f7 f9 49 89 10 31 c0 c3",
 "shrrem":"48 83 fe 3f 76 06 b8 01 00 00 00 c3 49 89 c8 89 f1 48 d3 ff 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 d1 48 f7 d1 48 09 c1 0f 94 c0 48 85 d2 74 d4 84 c0 75 d0 48 89 f8 48 89 d1 48 99 48 f7 f9 49 89 10 31 c0 c3"}.items()}
def parse_module(ir,name,target):return shared.shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE)
