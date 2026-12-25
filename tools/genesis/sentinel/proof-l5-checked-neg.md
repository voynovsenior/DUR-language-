# Checked negation and conditional absolute value machine leaves (Phase70)

Additional exact scoped L5 profiles:
* `arm64-i64-checked-neg`: actual LLVM19.1.7 ARM64 Mach-O object;
* `x86-i64-checked-neg`: actual LLVM19.1.7 System V x86-64 ELF object.

Admitted canonical IR8 signed i64 pure leaves (with trivial main, and any
other inventory entries in the same four admitted shapes):
1. `if(a<0){return -a;}else{return a;}`
2. `return (-a)+b;`
3. `return (-a)-b;`
4. `return a-(-b);`

Only these exact operation sequences/signatures are admitted. The established
strict object parsers validate complete symbol inventory, nonoverlapping
sizes/ranges, section flags/metadata, no text relocations and canonical
unwind relocation layout. For the selected symbol, compare every instruction
byte/word against the exact template, then independently decode the actual
instructions, registers, conditions, addresses and forward branches.

ARM64 abs: TBZ X0,#63 to nonnegative store, NEGS X0,X0, B.VC to success,
failure sets W0=1 and returns without store, success stores X0 to [X1] and
returns W0=0. Binary forms: NEGS X8,X0 or X1, B.VS to failure; exact ADDS/SUBS
operands, B.VC to success; failure no-store/status1; success status0 and
STR X8,[X2]. x64 abs: TEST RDI,RDI, JNS to store, NEG RDI, JNO to success,
failure EAX=1/RET, success stores RDI to [RSI] and EAX=0/RET.
Binary: NEG RDI or RSI, JO to failure; ADD/SUB RDI,RSI, JNO to success,
failure EAX=1/no-store; success stores RDI to [RDX] and EAX=0/RET.
All targets must land on admitted instruction boundaries and all instructions
must be visited by the bounded symbolic path walker. Store address is
exactly the ABI result pointer; status and result values are distinguished.

The independent path model carries register expressions, sign/overflow flag
origin, ordered arithmetic operations, path guard predicates, status, and
stores. It compares all three paths to the source-derived expressions and
guard order. Abs has nonnegative direct-store, negative successful-negation
store, and negative MIN overflow/no-store. Binary has first negation
overflow/no-store, second checked operation overflow/no-store, and success
single store. In particular, a first MIN negation trap is not algebraically
eliminated by rewriting the subsequent addition/subtraction.

Independent actual pinned Z3 tests establish over 64-bit bitvectors that
sign bit63 equals signed negativity; NEG overflow iff operand is MIN; ARM
SUBS 0-x signed overflow formula agrees with independent 65-bit widened
reference; and signed ADD/SUB overflow flag formulas and first/second
guarded paths agree with widened reference. All four queries UNSAT. This is
a bounded instruction semantics argument, not general machine proof or
a proof certificate. Valid ABI state, writable aligned output disjoint from
live stack and code, and platform instruction semantics are assumptions.
Other symbols, padding, unwind semantics, linked code, source lowering,
native ARM execution, fuel/trace and whole-program properties are excluded.

Fixtures are actual LLVM19.1.7 objects:
* ARM Mach-O SHA-256 `294d3d3c9cbbc62f02493f8e321b979eba3a4fce0e181107d553a30f5e10ba41`
* x64 ELF SHA-256 `8b3fd5a77b223866c812683b7a29ba8201f0fb434321bae58c366aba7556104f`

Tests regenerate both exact objects from actual canonical source/IR and
check the unified L5 scoped report; 1,824 single-bit selected instruction
mutations all refused. Targeted valid opcode changes (branch polarity,
wrong negation operand/sign bit) are also refused by independent decoded
path checking even with mocked successful byte template checking. Complete
object truncations and malformed IR are rejected. A native Linux x64 driver
runs 252 boundary-vector comparisons against original pinned DUR VM and
independent mathematical oracle with an unchanged output canary on every
trap. No ARM64 execution is claimed.
