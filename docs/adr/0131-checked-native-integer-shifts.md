# ADR 0131: integer bitwise operations and checked native shifts

DUR Next scalar integers have 64-bit two's-complement bit patterns.
The `~ & ^ |` family operates on the full pattern and returns an
`int`. The grammar orders product, sum, shift, comparison, equality,
bitwise and, xor, or, logical and, logical or. Binary operators group
left and eagerly evaluate their operands in order, unless an operand
traps. Adjacent `<<` and `>>` in infix positions are shifts; they do not
replace the separate angle tokens in generic types.

A signed right shift extends the sign. Both shifts require a count in
0..63. The left shift additionally traps if the signed result of
multiplication by the given power of two does not fit. The common
implementation checks that arithmetic right shifting the computed
candidate returns the original value. Executable errors distinguish
invalid counts from overflow; C, provider, and freestanding boundaries
use the existing arithmetic status. The verified IR checks integer
operands for unary complement and all integer bitwise/shift operations.

The native and deterministic-native compilers support this scalar rule.
This is not a change to the portable transaction interpreter's grammar,
wire formats, fuel schedule, or stable release status.
