# ADR 0158 — Checked narrow integer value types

Status: 2.1.5 development; not a stable conformance claim.

Add exact signed 8-, 16- and 32-bit and unsigned 8-, 16- and 32-bit integer
types. `byte` and `uint8` are one type. Unsigned and signed native
operators preserve the operand type, require equal operand types, and
trap on overflow, zero divisors and counts outside the selected width.
Unsigned right shift fills with zeros, signed right shift extends the
sign, and signed left shift rejects overflow. Unsigned unary negation
is not admitted.

The explicit typed local/return and fixed array literal contexts can
represent all of each type's range. There is no implicit conversion of
stored values; explicit integer-to-integer conversions return a typed
`CastError::OutOfRange` when the mathematical value cannot be represented.
Checked AST and ordinary verified IR both keep the exact operand width.
This change does not add float conversions for narrow integers, their
general inference through all expressions, their trait specialization,
their ABI layouts, or admission to the deterministic/VM profiles.
