# Ordered checked shift/sub machine leaves (Phase73)

Additional scoped L5 profiles:
* arm64-i64-checked-shift-sub: actual LLVM19.1.7 ARM64 Mach-O;
* x86-i64-checked-shift-sub: actual LLVM19.1.7 System V x86-64 ELF.

Four exact canonical pure IR8 signed i64 three-input shapes:
(a-b)<<c, (a-b)>>c, (a<<b)-c, (a>>b)-c.
The module must include trivial main and only these shapes as other entries.
Each selected leaf's complete instruction bytes, symbol inventory and exact
ranges, object section/relocation metadata, and canonical unwind metadata
shape are checked with existing strict object checkers. No text relocation
or arbitrary machine suffix is accepted.

The independent decoder validates actual registers, shift and compare
operands, count constants, condition flags and forward branch destinations.
It tracks symbolic expressions, guard predicates, performed arithmetic,
status, stores, and the original ABI output pointer token. On ARM the
unsigned compare is count > 63 or equivalently count < 64 for success;
x64 compares full 64-bit count against 63 and branches JA/JBE. Both reject
negative signed counts (large unsigned) and >63 values before any
hardware masked shift. x64 moves the result pointer out of RCX before
loading ECX/CL with the count; the decoder validates the original full
count guard before a low-32 count move is treated as equivalent, and
requires original ABI pointer provenance at the result store.
ARM LSL/ASR and x64 SHL/SAR implement the signed left/right shift.
For checked left shift, arithmetic shift back by the same count is
compared against the exact original pre-shift value; inequality triggers
status1/no-store. Right shift has no value-overflow guard.
SUB signed overflow is independently ordered before or after the shift
as specified in IR. No unselected later operation can erase an earlier
trap. All paths account for every selected instruction. There are four
paths for left-shift compositions and three for right-shift compositions.

The ABI conveys status1/no-store for both invalid count and arithmetic
overflow, not separate native error category values. The proof model
distinguishes the guard that first fails and matches ordered IR fault
semantics within that ABI limitation. Success returns status0 and exactly
one store to the original result pointer. Valid platform return address,
stack, and writable aligned output disjoint from code and live stack
are assumptions.

Independent pinned Z3 tests prove 64 concrete-count lemmas, one per
count 0..63: the machine left low word equals the low bits of a
sign-extended 128-bit reference shift; the arithmetic reverse check
signals precisely when the signed widened result is not representable
as i64; and arithmetic right shift equals the low bits of the widened
signed reference. Additional two 64-bit lemmas prove count guard equivalence
(including negative counts, >63, low6 masking and low32 move under valid
guard) and signed SUB overflow/low word versus 65-bit widened reference.
All 66 actual queries UNSAT. The path model compares the ordered complete
source/machine guards and expressions; no unchecked count case is covered
by a hardware-masked value. This is a bounded instruction proof, not a
general machine or source proof and not a certificate.

Actual fixture objects from pinned LLVM19.1.7:
* ARM Mach-O SHA-256 8afab8041479b88cf0e82a87768d116f86aec06db7e8bc56596b844395894b21
* x64 ELF SHA-256 a247642c09c48bd8e4a2ca04202875e9a084246f9a91e0c2943749285be35cb1

Tests regenerate both exact objects from actual source and canonical IR,
check unified report, reject 2,696 single-bit instruction mutations,
malformed IR and complete object truncations, and reject count guard
inversion, threshold/count move mutation, reverse-compare polarity mutation
wrong output pointer, and replacement of each actual SUB by ADD even with mocked successful byte template checking.
1,152 native Linux x64 and original pinned DUR VM comparisons against
independent signed integer arithmetic test valid and invalid counts, both
first/second arithmetic overflow, exact original VM fault kind and PC
(first operation PC2 or second PC4), and unchanged output canary for all
native traps. No native ARM execution, source lowering, linked/unwind
semantics, other symbols, general machine proof, fuel/trace or certificate
is claimed.

The independent decoder is shared with the existing Phase72 addition
profile, but admission remains separate: no mixed or arbitrary module is
accepted, the previous profile ID and scope are unchanged, and the SUB
flag predicate is established by signs of opposite-sign operands and the
sign change from the minuend. Each arithmetic operation is ordered and
exactly matches its source argument direction.
