# ADR 0147 — Contextual unsigned integer literals

Status: 2.1.5 development; not a stable conformance claim.

Lex nonnegative integer magnitudes through the full 64-bit window. In the
initializer of an explicitly typed `uint64` or `uint` local, or the complete
return value of an ordinary function with that return type, a single literal
has type `uint64`. Parentheses are transparent. For a directly typed
`uint64[N]` array initializer or return, the same rule applies to each
literal element; ordinary unsigned-valued element expressions remain valid.
Repeated digit separators, suffixes, and malformed bases remain rejected.

Without one of these contexts the signed literal rules are unchanged:
positive values outside the signed range fail, and the magnitude 2^63 is
valid with a leading minus only under the existing signed rule. An
out-of-range contextual magnitude is rejected at the literal before checking
or Rust emission. The code generator does not silently convert stored signed
values. General contextual inference through operators, call parameters,
record fields, matches, plain stores and constants is outside this stage.
