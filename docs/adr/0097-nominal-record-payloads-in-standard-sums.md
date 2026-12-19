# ADR 0097: nominal record payloads in standalone standard sums

Status: bounded extension of ADRs 0081, 0087 and 0092 in the ordinary native
profile. This adds neither borrowed records nor arbitrary lifetime inference.

A standalone `Option` or `Result` may contain an exact, resolved named record
type as a payload leaf. This applies to parameters, results, constructor
values and locals (including scoped-module APIs). An affine record leaf makes
all its enclosing wrappers affine, irrespective of the selected tag. A Copy
record makes no wrapper affine by itself. Copy-only builtin and user enum
leaves retain their previous behavior. Sharing or changing a spelling
does not bypass type identity or import visibility. This change does not
introduce inference of affine values or records as generic arguments.

Named affine wrappers and owned named payloads require explicit `move`
before consumption or transfer. Some and Ok yield a fresh initialized place
when matched or propagated by `?`. An Err with an affine record is moved
into the enclosing Result on the early-return edge, with exactly the same
error type. Existing record-field move and loan rules apply once the value
has been extracted. The wrapper is consumed even when a branch contains no
owner. A wrapper cannot be borrowed directly or turned into a loan of its
payload.

A nominal record leaf contributes its complete sealed record width,
including nested fields. Every enclosing tag adds one cell; Result charges
the larger alternative. The sixteen-level wrapper limit and existing
512-cell function frame cap still apply. The limit measures compiler
layout cells, not native byte layout.

Nominal leaves are still not allowed in wrappers embedded in a record
field or user enum variant, so such wrappers cannot create a recursive
nominal layout. References and arrays remain forbidden as standalone
payload leaves. Native determinism, freestanding code, VM, FFI and
separate scalar modules are not widened. Safe Rust lowering continues
to require move-only behavior for each affine field.
