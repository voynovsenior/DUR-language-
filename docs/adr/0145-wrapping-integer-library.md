# ADR 0145 — Explicit wrapping signed integer library functions

Status: 2.1.5 development; not a stable conformance claim.

Add three pure prelude functions `wrapping_add(int,int) -> int`,
`wrapping_sub(int,int) -> int` and `wrapping_mul(int,int) -> int`.
Each returns the signed interpretation of the low 64 bits of the exact
mathematical result. Operands are evaluated once, left to right. Failure
while evaluating an operand is not caught. Direct arithmetic operators
retain their existing checked overflow behavior.

The native scalar verifier independently requires two signed 64-bit operands;
ordinary fallback, the verified deterministic source profile, and scalar C
exports use the platform-independent signed Rust primitives, without adding a
host import or extra source statement. The prelude names are not client-defined
function definitions. This does not add other widths, constant-call folding,
division, implicit wrapping, or any DUR2/DUR3 VM opcode.
