"""Phase79 actual LLVM19 signed checked division/remainder with add/sub."""
import sentinel_typed_checked_divshift as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-divarith-macho-arm64-v1",X64:"dur3-l5-ir8-divarith-elf-x86_64-v1"}
SCOPE=("Selected pure signed i64 eight three-input ordered expressions: quotient or remainder composed with ADD or SUB, both orders. "
       "Exact decoded same-operand zero-divisor and MIN/-1 guards, signed SDIV/MSUB or sign-extended IDIV quotient/remainder, "
       "signed checked arithmetic overflow, complete ordered first faults, exact result and original ABI pointer/status. "
       "ISA signed quotient/remainder semantics are explicit premises. Valid stack/return and writable aligned output disjoint "
       "from code and live stack. Faults share status1/no-store. Not linked code, unwind semantics, native ARM execution, "
       "source correctness, VM fuel/trace, other symbols or whole-program proof.")
KINDS={}
ARM_CODES={}
X64_CODES={}
for name,first,second,xop in (("add",0xab010008,0xab020108,"01"),("sub",0xeb010008,0xeb020108,"29")):
    for qr in ("div","rem"):
        KINDS[name+qr]=(name,qr);KINDS[qr+name]=(qr,name)
        after=(0xb40000a2,0x35000089,0x9ac20d08,0x2a1f03e0,0xf9000068,0xd65f03c0) if qr=="div" else (0xb40000c2,0x350000a9,0x9ac20d09,0x2a1f03e0,0x9b02a128,0xf9000068,0xd65f03c0)
        ARM_CODES[name+qr]=(first,0x54000067,0x52800020,0xd65f03c0,0xd2f00009,0x52800020,0xeb09011f,0xba410840,0x1a9f17e9)+after
        before=(0xb40000e1,0x370000c9,0x9ac10d08) if qr=="div" else (0xb4000101,0x370000e9,0x9ac10d09,0x9b01a128)
        ARM_CODES[qr+name]=(0xd2f00009,0xaa0003e8,0xeb09001f,0x52800020,0xba410820,0x1a9f17e9)+before+(second,0x54000066,0x2a1f03e0,0xf9000068,0xd65f03c0)
        store="01" if qr=="div" else "11";reg="c0" if qr=="div" else "c2"
        X64_CODES[name+qr]=bytes.fromhex(f"48 {xop} f7 71 06 b8 01 00 00 00 c3 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 d6 48 f7 d6 48 09 c6 0f 94 c0 48 85 d2 74 dc 84 c0 75 d8 48 89 f8 48 89 d6 48 99 48 f7 fe 48 89 {store} 31 c0 c3")
        X64_CODES[qr+name]=bytes.fromhex(f"49 89 d0 48 b8 00 00 00 00 00 00 00 80 48 31 f8 48 89 f2 48 f7 d2 48 09 c2 0f 94 c0 48 85 f6 74 11 84 c0 75 0d 48 89 f8 48 99 48 f7 fe 4c {xop} {reg} 71 06 b8 01 00 00 00 c3 48 89 {store} 31 c0 c3")
def parse_module(ir,name,target):return shared.shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE)
