# ADR 0142: checked ordinary native scalar casts

`cast<T>(expr)` has type `Result<T, CastError>`; the ordinary supported
primitive pairs are identity, int↔float64, int↔char and int↔bool. Wrong
pairs are rejected statically. Out-of-range runtime conversions produce
the copyable value `CastError::OutOfRange` in the Err alternative and
never substitute a saturation or replacement value. Float-to-int
truncates toward zero after range validation. Int-to-float must preserve
the exact integer, including correct treatment of the top i64 boundary.

The checked AST and typed IR share the same pure native cast routines.
The IR verifier independently checks allowed input/target pairs and
constructs the exact result type. Ordinary result matching and error
propagation work unchanged. The restricted profile, foreign ABI and
portable VM formats do not gain casts or CastError through this rule.
