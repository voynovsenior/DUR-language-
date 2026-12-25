# Checked signed division and shifts (Phase77)

Separate selected-object L5 profiles arm64-i64-checked-divshift (ARM64
Mach-O) and x86-i64-checked-divshift (Linux x64 ELF) qualify the exact
four pure signed i64 IR8 three-input expressions:
(a/b)<<c, (a/b)>>c, (a<<b)/c, (a>>b)/c. Other symbols must be trivial
main or complete functions of those four admitted shapes. Remainder
operations and arbitrary machine code are not supported by this profile.

The independent decoder checks complete exact selected instruction bytes,
strict object symbol inventory and ranges, sections, relocations and
canonical metadata alongside independent symbolic machine paths.
ARM actual guard code compares dividend to MIN, conditionally runs
CCMN divisor,#1 with default NZCV=0 when dividend is not MIN, then
CSET EQ forms the MIN/-1 overflow predicate. CBZ rejects divisor 0,
then TBNZ bit0 or CBNZ rejects that exact overflow predicate. SDIV
must use the exact two operands whose guards have both succeeded.
On x64 actual code computes (dividend XOR MIN) OR (NOT divisor) and
SETE from zero; TESTQ on the same divisor checks zero, TESTB on
the partial register from SETE checks overflow. The decoder tracks
partial AL/CL writes separately and does not treat the upper register
as a full scalar. CQO must sign-extend the exact RAX dividend into
RDX before checked IDIV of the guarded divisor. Return uses the actual
quotient (not the discarded remainder). All relevant register
identities, output pointer preservation, signed shift operands,
full-width count guard and reverse-shift comparison are checked.
Actual x64 branches may jump backwards to a shared fault return, but
the complete decoded path walk rejects cycles and non-instruction targets.

Division-before-shift on ARM may delay SDIV until after the valid-count
guard: once its zero and overflow guards have succeeded, division is
a pure total operation on that restricted domain. The proof compares
guard order and expressions, not whether that guarded pure quotient
was physically computed on a later failing count path. First zero
divisor or MIN/-1 must precede invalid subsequent shift count; if shift
is first an invalid/overflowing shift suppresses division predicates.
Left shift uses same-count arithmetic reversal of exact low result;
right shift is signed. There are five paths for left-shift compositions,
four for right-shift compositions. All failure cases return status1
and write nothing. Successful path returns status0 and stores exact
result once to original ABI output pointer. Native faults share status1;
no native separate category encoding or VM fuel/trace equivalence.

68 actual pinned Z3 UNSAT queries: 64 fixed valid-count widened shift
lemmas, one full 64-bit count guard masking lemma, one joint equivalence
of ARM conditional and x64 XOR/NOT/OR overflow guard to MIN/-1,
one CQO full signed dividend lemma, and one abstract quotient
representability lemma. The last uses a mathematically established
magnitude bound for integer truncation toward zero with nonzero divisor:
|q|<=|a|; if |b|=1 then |q|=|a|; if |b|>1 and |a|>0 then
|q|<|a|. These follow from |q|=floor(|a|/|b|). Given those bounds and
the signs, it proves any overflow is exactly positive 2^63 from
MIN/-1; all negative magnitudes <=2^63 fit. ISA SDIV/IDIV signed
truncation semantics are explicit premises. No nonlinear symbolic
proof of physical divider or arbitrary machine code is claimed.
Decoded expression and guard identity compose the bounded lemmas.

Actual LLVM19.1.7 object SHA-256:
* ARM64 Mach-O f6f8785c2bc412dcf4dfed6c659cdf9691e7860794cf3c4be1d145b89a2e225a
* x64 ELF 769e1bf581908c5ef45fee7bb31a2f897b8c17a0aafb0a980cf46ed2cb36a1c7

Tests regenerate exact actual objects and canonical IR; reject 4736
selected single-bit instruction mutants and complete object truncations,
cross-target/IR/profile changes. Independent decoder controls bypass
the template checker and reject invalid divisor predicate, wrong
operand, flags, CQO, count/reversal and result pointer mutations and
a cycle substituted for the actual acyclic backwards fault branch.
1184 actual native Linux x64 and original VM observations (including
all signs of nonintegral division quotients) compared to independent
Python integer arithmetic with truncation toward zero. Check all
first fault category and VM PC outcomes, native unchanged result
canary on any failure. A valid stack, return address, and writable
aligned 8-byte output disjoint from code and live stack are assumptions.
No native ARM execution, source correctness, linked code, unwind
semantics, other symbols, whole-program proof or certificate.
