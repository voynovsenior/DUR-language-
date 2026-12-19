# ADR 0156 — Unsigned and character value traits and function generics

Status: 2.1.5 development; not a stable conformance claim.

Include `uint64` (including its `uint` alias) and `char` in the
concrete scalar key set for value-based static traits, concrete
associated equalities and generic function specialization. Dispatch
through a scalar bound includes both receiver types in the existing
transitive effect traversal. The ordinary explicit and inferred paths
must resolve the same implementation. Aliases identify one type, not
two implementation slots.

Borrowed scalar trait receivers remain restricted to `int` and `bool`.
The eager bounded nominal generic record and enum profile is not expanded
by this change, and the separate deterministic native and VM profiles
do not admit these new types.
