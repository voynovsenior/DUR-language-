# ADR 0162 — Named loans of unsigned, character and binary64 values

Status: 2.1.5 development; not a stable conformance claim.

Add ordinary shared and exclusive reference types for `uint64` (including
its `uint` alias), `char` and `float64`. Reuse the named scalar-place
checker for local values, proven record projections and source-bound
reference results using `from`. A returned projection is valid only when
the named origin, path, scalar type and access mode match. Reborrow and
alias conflicts keep existing diagnostic rules.

Named scalar reference regions do not constitute general inferred lifetime
or concurrency support. Borrowed static-trait receivers retain the existing
`int`/ `bool` restriction. Deterministic source, VM and C ABI admission
are unchanged. Other new widths are not included here.
