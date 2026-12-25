# Sentinel L5 — bounded constant-return conditionals (experimental)

Profiles `dur3-l5-ir8-constant-select-macho-arm64-v1` and
`dur3-l5-ir8-constant-select-elf-x86_64-v1` admit only canonical IR8 functions
of two signed i64 inputs, one of six comparisons eq/ne/lt/le/gt/ge, an exact
`brfalse 6`, and two positive distinct ascending u16 literals returned as
i64. True path returns the smaller literal; false path returns the larger.
Mandatory trivial main is included in inventory but cannot be selected.
No reversed/negative/zero/equal literals, calls, locals, arbitrary
branch targets, unbounded CFG or arbitrary machine code are admitted.

ARM64 exact selected interval starts CMP X0,X1. For a nonadjacent constant
pair MOVZ W8,false and MOVZ W9,true zero-extend u16 constants into i64
registers. CSEL X8,X9,X8,cond selects true or false using signed CMP flags
or Z flag (equality). MOV W0,WZR sets success status, STR X8,[X2] and RET.
If false=true+1, the exact adjacent template is CMP, MOVZ W8,true,
MOV W0,WZR (does not alter flags), CSINC X8,X8,X8,cond (true takes X8,
false adds one), STR X8,[X2], RET. Addition cannot overflow because both
literals are positive u16; no other constant synthesis template is admitted.

SysV x86-64 uses CMP RDI,RSI, inverse signed/equality Jcc rel8=10 landing
exactly at byte 15 (first false-arm instruction) from next instruction
byte 5. True arm stores true imm32 to [RDX], XOR EAX,EAX and RET. False
arm stores false imm32, XOR EAX,EAX and RET. MOV r/m64,imm32 sign-extends
the immediate; admitted positive u16 is exactly represented. Both paths
store precisely once and return zero status.

Exact selected bytes, full inventory and symbol size, strict shared ELF
CIE/FDE and Mach-O compact-unwind metadata gates are mandatory; no text
relocations. Alternative compiler layouts are rejected even if equivalent.
ABI assumptions: valid return address/stack and an aligned writable 8-byte
result pointer disjoint from code and live return stack. Not source
correctness, other symbols, alignment gaps, linked code, arbitrary memory
safety, unwind semantics, native ARM execution, fuel/trace or whole-program
proof. No certificate.

Direct standalone (object treated as data by checker):

    python3 tools/genesis/sentinel/sentinel_typed_constant_select.py input.durir output.o lt --target x86_64-linux

Integrated report:

    python3 tools/genesis/sentinel/sentinel_typed_report.py input.dur --compiler /trusted/dur-genesis \
      --compiler-sha256 EXACT_SHA256 --function lt --object output.o \
      --machine-profile x86-i64-constant-select

Use `arm64-i64-constant-select` for macOS Mach-O. Report VERIFIED is scoped;
certified=false, certificate=null. Actual LLVM19 output fixtures cover all
six comparisons, adjacent 1/2 and 65534/65535, other literals including
32768/50000 and 3/65535, with eight functions. All 3,328 selected instruction
bit mutations and every truncated object prefix are refused. Independent
signed flags/literal decode checks 648 input pairs for each architecture;
actual native Linux x64 and original VM compare over the same 648 pairs
against independent mathematics. Only exact trusted fixture objects are
executed by the native test.
