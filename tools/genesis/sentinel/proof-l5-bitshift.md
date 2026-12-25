# Checked shift composed with total bitwise operations (Phase74)

Separate selected-object L5 profiles:
* arm64-i64-checked-bitshift: actual LLVM19.1.7 ARM64 Mach-O;
* x86-i64-checked-bitshift: actual LLVM19.1.7 System V x86-64 ELF.

Exact canonical pure IR8 signed i64 three-argument expressions, twelve shapes:
(a & b) << c, (a & b) >> c, (a << b) & c, (a >> b) & c,
with OR and XOR in the same four orders. The module must contain trivial
main and only these shapes as other functions. Previous ADD/SUB profiles
retain their original profile identifiers, scope and admission.

The independently decoded machine paths track full-width unsigned count
guard, shift inputs, same-count arithmetic reverse check against exactly
the original pre-shift value, branch predicate and target, bitwise operand
direction, logical results, actual register and original ABI output pointer
provenance, returned status register and exactly one result store on success.
All paths cover the complete selected instruction extent. The exact template
and strict complete object metadata checks remain mandatory, including
symbol inventory and ranges, relocation/unwind shape and section boundaries.

The actual emitted LLVM code moves the pure total AND/OR/XOR into the
valid-count path even for source bitwise-before-shift. This is safe only
because the admitted logical operation on signed i64 is total, has zero
external effects and cannot itself trap. We keep its exact expression
provenance in the shift operand and final value, but omit its execution
from the trace of fault-capable arithmetic. The independent expected path
therefore allows no bitwise result on invalid-count paths, while preserving
the checked shift's precise guard and result. This proof does not claim
instruction/VM fuel or trace equivalence. There are exactly three paths
per left shift (invalid count/no-store, overflow/no-store, success) and two
per right shift (invalid count/no-store, success). AND after an overflowing
left shift may not mask away overflow. x64 logical flags are conservatively
discarded; any later branch requires fresh checked predicate flags.

64 actual pinned Z3 UNSAT fixed-count lemmas prove left low bits, widened
signed 128-bit reference, arithmetic reversal overflow equivalence and
arithmetic right-shift reference. The full-width count lemma proves signed
negative and >63 rejection and lossless low32/low6 under the guard. Three
additional queries prove each machine AND/OR/XOR 64-bit result against a
separately built Boolean truth relation for every bit. All 68 queries are
UNSAT. The path proof composes these universal operation lemmas by exact
decoded expression substitution; no solver result on an unconstrained
machine program is claimed.

Actual LLVM fixture SHA-256:
* ARM64 Mach-O c871a9f69e08ef020f6e7c631a19ed956525994db18df84cfb7196d627f0a8f6
* x64 ELF c7c02f6695edee09ce317c1036f943dff61492ce42efe5e70c017d96ba37ccbb

Tests regenerate exact actual objects and canonical IR, verify selected
receipts, reject 7728 single-bit instruction mutants and all truncations,
cross-target/IR/profile mutations. Independent decoder tests bypass the
template verifier and reject wrong logical operation, invalid count/shift
reverse polarity, compare operand/provenance and wrong result pointer.
3456 native Linux x64 and exact original VM comparisons against independent
signed integer arithmetic check invalid full-width counts, checked overflow,
exact VM trap category and PC, preserved native output canary. Both native
fault types share ABI status1, not separate native error category values.
Valid return address/stack and writable aligned output disjoint from code
and live stack are assumptions. No actual ARM execution, linked code,
unwind semantics, full source proof, whole-program proof or certificate.
