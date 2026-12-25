# Sentinel L5 — three-input bitwise compositions (experimental)

Profiles `dur3-l5-ir8-bitwise-tri-macho-arm64-v1` and
`dur3-l5-ir8-bitwise-tri-elf-x86_64-v1` admit exactly eight canonical
IR8 expressions over three signed i64 inputs:

* a & b & c
* a | b | c
* a ^ b ^ c
* (a | b) & c
* (a & b) | c
* (a & b) ^ c
* (a & c) | (b & ~c), per-bit mask selection
* (a & b) | (b & c) | (a & c), per-bit majority

With mandatory trivial main (not selected), every function in the
inventory must match one of these shapes. No arbitrary expression
trees, arithmetic, shifts, branches, calls, locals or effects.
Exact emitted selected machine interval and strict shared metadata
and relocation checks are required. No relocation can target text.

ARM64 ABI: arguments X0/X1/X2; result pointer X3. Model decodes actual
logical register opcode (AND, BIC, ORR, EOR) plus explicit Rm/Rn/Rd
from actual words, admitting only no-shift 64-bit forms, restricted
registers 0/1/2/8/9 and result destinations 8/9, plus exact MOV W0,WZR,
STR X8,[X3], and RET. Uninitialized register use denied.
SysV AMD64: RDI/RSI/RDX arguments, RCX output pointer. Decode actual
REX.W MOV/AND/OR/XOR with mod=11 and restricted register numbers
RAX/RDX/RSI/RDI. Exact MOV [RCX],RDI is sole admitted store; XOR EAX,EAX
and RET exact. No high registers, nonzero displacement, alternative
memory addressing or noncanonical instruction form.

Mask-select x64 is optimized from source to ((a ^ b) & c) ^ b; the finite
truth-table model validates the transformation without trusting LLVM's
claimed algebra. Majority uses two temporaries on ARM64 and RAX/RSI
on x64. Independently evaluate canonical source stack and actual
decoded machine operations over eight rows at (a,b,c)=000..111.
All admitted register operations work independently on each of 64
bit positions (no carries, shifts or width changes to stored result).
Eight-row equality therefore proves equivalence for all input
bit patterns under these instruction/ABI assumptions. Require exactly
one result store, zero ABI status and a terminal return. A deliberately
wrong expected-template mapping and matching wrong bytes are separately
rejected by truth-table comparison. A receipt includes all eight rows.

ABI assumptions: valid return address/stack and aligned writable 8-byte
output disjoint from executable code and live stack. Nonselected symbol
semantics, alignment gaps, linked code, unwind semantics, source
correctness, arbitrary pointer validity, interrupts, fuel/trace and
whole-program proof excluded. Native ARM execution not claimed.
No general certificate. Alternative layouts not covered by the exact
admitted templates fail closed.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_bitwise_tri.py input.durir output.o mask --target x86_64-linux

Integrated report profiles:
`x86-i64-bitwise-tri` and `arm64-i64-bitwise-tri`.
Report VERIFIED remains scoped, certified=false and certificate=null.

Verified actual LLVM19 regenerated objects on both targets, all 2,296
selected machine bit mutations refused, every truncated prefix, malformed
IR and cross-target objects refused. 128 explicit proof-table rows
(8 functions × 2 targets × 8 inputs) checked with independent oracle.
Actual native Linux x64 and original VM compared against independent
integer results on 5,832 triples including signed endpoints and bit
patterns. Only exact trusted fixture objects are executed.
