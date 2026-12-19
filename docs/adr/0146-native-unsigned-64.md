# ADR 0146 — Native unsigned 64-bit primitive

Status: 2.1.5 development; not a stable conformance claim.

`uint` and `uint64` name the same value type with range 0 through
2^64−1. The ordinary source compiler and verified/ordinary native
paths support locals, function signatures, Copy aggregates and use with
standard tagged values. Signed and unsigned operands cannot be mixed
implicitly. This stage uses explicit checked `cast<uint64>(int)` and
`cast<int>(uint64)`; narrowing outside the target range returns
`CastError::OutOfRange` without executing a trap. Identity casts succeed.

Unsigned arithmetic is checked, not wrapping. Subtraction below zero and
addition/multiplication/left shift outside range trap; division and remainder
by zero trap. Bitwise complement is valid, unary minus is not. For shifts,
the two operands have the same integer type; counts 64 and above trap and
unsigned right shift fills with zeros. Compound bitwise operations use the
same arithmetic and one destination evaluation.

The CLI entry remains `int main()`. Integer literal contextual typing,
other integer widths, unsigned floating and char conversions, generic
specialization keys, refs to unsigned scalar places, and the independent C ABI,
deterministic source and VM profiles are not expanded here.
