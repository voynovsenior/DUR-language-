# ADR 0161 — Checked binary32 for ordinary native sources

Status: 2.1.5 development; not a stable conformance claim.

Add IEEE 754 `float32` with finite values, signed zero, normal values and
subnormals. In explicitly typed float32 local initializers and complete
returns, a decimal literal is parsed directly to binary32; it must not
first round to binary64. The same applies to elements within a directly
typed fixed-array literal. Typed operands preserve their width.
Arithmetic rejects nonfinite results and division or remainder by zero,
with finite underflow allowed. This is separate from the existing
ordinary finite `float64` semantics.

Exact narrowing conversions from `int` or `float64` are recoverable,
including loss of precision or range. Widening finite binary32 values to
binary64 is exact. Conversion to int uses the existing checked
truncate-towards-zero rule after exact widening; no implicit arithmetic
promotion or default literal type change is introduced.

Both ordinary AST fallback and verified scalar IR support the new value
type and reject nonfinite binary32 immediates independently. This change
does not extend the deterministic source/VM profiles, C ABI,
float-specialized generic nominal keys, or the full IEEE NaN contract.
