# ADR 0164 — Checked 128-bit integer values and literal contexts

Status: 2.1.5 development; not a stable conformance claim.

Add ordinary `int128` and `uint128` with checked arithmetic and same-type
operands. Signed division truncates toward zero. Unsigned right shifts
fill with zeros; signed right shifts extend the sign. Invalid shift counts,
out-of-range left shifts, arithmetic overflow and zero divisors trap.
A signed minimum or unsigned maximum literal is admitted in an explicit
typed local, return or fixed-array literal context. Without such a context
the existing signed 64-bit literal rules remain unchanged.

Explicit integer conversions are recoverable and range-checked across the
supported widths. Signed/unsigned 128-bit values retain a full word in
ordinary checked AST lowering and verified native IR. Binary floating
conversions, 256-bit integers, generic specialization keys, FFI
representations, and deterministic source/VM admission are not defined by
this development slice.
