# Checked unary negation and binary shifts (Phase76)

Separate L5 selected-object profiles arm64-i64-checked-negshift (ARM64
Mach-O) and x86-i64-checked-negshift (Linux x64 ELF) qualify exactly
four pure signed i64 two-input canonical IR8 shapes:
(-a)<<b, (-a)>>b, -(a<<b), -(a>>b).
The module must consist of trivial main and functions matching those
shapes, with two distinct named i64 parameters. Three-input profiles
retain their original scope, inventory and ABI.

The independent decoder checks actual ARM NEGS (SUBS from zero register)
and x64 NEG (64-bit /3 register form), source/destination register
identity, signed overflow (ARM V / x64 OF), and the ordered count
guard and arithmetic reversal check. Count comparison is unsigned
against 63 or, for successful ARM LO, 64. Negative signed counts are
large unsigned and rejected. The full-width count check precedes
masked machine shift; arithmetic reversal requires same count,
same low shift result and original value. The complete exact
instruction extent is decoded and every path accounted for.
Strict selected bytes, object symbol inventory and offsets, relocation
and section/unwind metadata restrictions remain mandatory.

Unlike prior three-input shift compositions, the original output
pointer is X2 on ARM and RDX on x64, while the two arguments originate
in X0/X1 and RDI/RSI respectively. Pointer provenance is checked
through all writes, as is the actual return status register.
A checked negation of minimum i64 overflows. If negation is first,
that overflow must take precedence even when shift count is invalid.
If checked shift is first, a failed shift must not reach negation.
All invalid count / arithmetic overflow paths return status1 and never
store, success returns status0 and exactly one result store. Four paths
per left shift, three per right shift. Native ABI uses one fault status,
not individual fault category values.

66 actual pinned Z3 UNSAT queries: 64 fixed valid-count signed shift
lemmas proving low word against sign-extended 128-bit reference,
arithmetic reversal overflow iff unrepresentable, and arithmetic right
shift reference; full signed count range and low32/low6 preservation
under the count guard; and 65-bit widened negation lemma proving its
low word and signed overflow equivalence to input 0x8000000000000000.
The ordered symbolic decoded paths compose these lemmas by exact
expression identity.

Actual LLVM19.1.7 object SHA-256:
* ARM64 Mach-O f4fced597de2410a6bb0e028800d461690b840ea2dfa07f49ff405c591589fff
* x64 ELF d7f5da5c60b2e53531287a391351c9fe0fae90d751e344273c0dd38e3075ef8a

Tests regenerate exact actual objects and canonical IR; reject 2600
selected single-bit instruction mutants and object truncations,
cross-target/IR/profile/arity changes. Independent decoder controls
bypass the exact-byte checker and reject wrong unary source register,
neg/shift/count branch polarity, and result-pointer substitution.
576 actual native Linux x64 and original VM observations compared
against Python independent signed arithmetic: boundaries, invalid counts,
earliest neg/shift overflow, exact VM category and PC, unchanged native
output canary. Valid return address, stack and writable aligned output
disjoint from code and live stack are assumptions. No proof of source
correctness, linked code, unwind semantics, other symbols, native ARM
execution, VM fuel/trace, whole-program correctness or certificate.
