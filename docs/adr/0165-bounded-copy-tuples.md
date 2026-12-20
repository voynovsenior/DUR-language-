# ADR 0165 — Bounded structural Copy tuples

Status: 2.1.5 development; not a stable conformance claim.

Add structural `Tuple<T1, T2, ...>` types, with one to eight ordered
positions and the same type in corresponding positions required for
assignment. The literal is `(x, y)`, or `(x,)` for one item; `(x)`
remains ordinary grouping. Fixed decimal projections `.0` through `.7`
return the value at that position, and chained projections are legal on
nested tuples. Tuple operands evaluate one time, left to right. Bounds are
checked before ordinary native emission.

Tuples may contain bounded Copy leaves and admitted Copy wrappers/nested
tuples. Total transitive tuple payload is capped at 64 scalar cells and
type nesting follows the existing bounded standard type limit.
Ordinary native lowering uses checked Rust tuple values. This slice does
not admit affine members, tuple ownership patterns, tuple fields as
borrowable places, tuple equality, FFI layout or deterministic VM support.

Ordinary concrete associated projections (ADR 0108) in a tuple annotation
normalize to their unique linked scalar type before checking the tuple's
Copy shape, including inside nested tuple positions. This adds no cast
and does not weaken scope, coherence, or payload limits.
