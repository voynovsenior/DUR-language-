"""Phase73 actual checked shift/sub leaves; shared independently decoded arithmetic semantics."""
import sentinel_typed_checked_shift_comp as shared
ARM=shared.ARM;X64=shared.X64
arm=shared.arm;elf=shared.elf
PROFILES={ARM:"dur3-l5-ir8-shift-sub-macho-arm64-v1",X64:"dur3-l5-ir8-shift-sub-elf-x86_64-v1"}
SCOPE=shared.SCOPE.replace("(a+b)<<c, (a+b)>>c, (a<<b)+c, (a>>b)+c","(a-b)<<c, (a-b)>>c, (a<<b)-c, (a>>b)-c").replace("ordered ADD signed","ordered SUB signed")
KINDS={k.replace("add","sub"):tuple("sub" if x=="add" else x for x in v) for k,v in shared.KINDS.items()}
# Actual LLVM 19.1.7 emits SUBS/SUB instead of ADDS/ADD, same control/data format.
ARM_CODES={k.replace("add","sub"):tuple((w|0x40000000) if w&0xffe0fc00==0xab000000 else w for w in v) for k,v in shared.ARM_CODES.items()}
X64_CODES={k.replace("add","sub"):v.replace(bytes.fromhex("48 01"),bytes.fromhex("48 29")) for k,v in shared.X64_CODES.items()}
def parse_module(ir,name,target):return shared.parse(ir,name,target,KINDS,ARM_CODES,X64_CODES)[0]
def check(ir,obj,name,target):return shared.check(ir,obj,name,target,KINDS,ARM_CODES,X64_CODES,PROFILES,SCOPE)
