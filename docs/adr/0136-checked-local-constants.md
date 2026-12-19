# ADR 0136: checked local scalar constants

A local `const` has an explicit `int`, `int64`, or `bool` type.
The parser evaluates bounded scalar initializers before declaring the
binding. Earlier constants may be referenced in the same or outer
lexical scope; local variables and loop or match bindings shadow them.
No calls, allocation, casts, or environment reads are allowed.

All initializer parts must type-check even when a short-circuited branch
does not execute. Executed arithmetic uses the signed range and trap
rules of the native scalar profile. Invalid initializers report a byte
offset instead of producing an executable that traps later. The folded
value enters all later passes as an ordinary typed immutable local,
with the existing resource accounting. This does not introduce global
constants, functions evaluated during compilation, or an instruction
format change.
