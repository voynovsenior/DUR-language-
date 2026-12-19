# ADR 0144 — Checked integer bitwise and shift assignment

Status: 2.1.5 development; not a stable conformance claim.

Add assignment-only `&=`, `^=`, `|=`, `<<=`, and `>>=`, with
longest-match recognition of each operator. They require a mutable int
(i64) binding, an admitted Copy-record int field, or an admitted int array
element. No float, bool, or integer promotion is permitted. Dereference
assignment continues to admit only plain `=` in this slice.

As for arithmetic compound assignment, the destination and old value are
resolved before the RHS. The array index is evaluated and checked once, before
the RHS. Only a successful operation writes the new value. The checked shift
rules coincide with the corresponding binary operations; there is no unsigned
conversion or wrapping. The matching scalar C ABI export uses its existing
arithmetic failure status, and ordinary verified IR retains one source-statement
fuel charge. No VM wire operation or tariff is added by this change.
