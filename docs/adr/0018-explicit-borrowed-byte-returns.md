# ADR 0018: explicit shared Bytes return lifetime (next DUR development slice)

Historical note: [ADR 0025](0025-exclusive-byte-return-loans.md) extends this
profile to source-bound exclusive results. The shared-return rules and the
other scope limits below are unchanged; only the exclusion of exclusive
results is superseded.

A free function may return a shared byte reference when its signature explicitly names one
borrowed parameter as the result's sole origin:

```c
ref Bytes view(ref Bytes source) from source {
    return ref source;
}
```

The suffix is `from IDENT` directly after the parameter list. The named input must be
`ref Bytes` or `mut ref Bytes`, and the result must be `ref Bytes`. An unannotated
reference result and all exclusive reference results are rejected, as are an unknown
origin, an owned/value origin and the annotation on other result types.

After name and type checking, each return must have a known shared loan whose original
owner is the caller-supplied referent of the named parameter. The checker uses unique
places after binding resolution; comparing name spellings cannot accept a shadowing
local. Returning a reference to any local owner, to an owning parameter, or to a
different borrowed parameter is rejected (DUR-O005), including indirectly through
another function returning a view. Returning a local *reference binding* derived from
the declared parameter is permitted. Every return is checked conservatively, including
syntactically unreachable ones.

Calls evaluate inputs left to right and keep all input loans live until the call boundary.
Only the result loan derived from the declared input can live beyond that boundary.
Its source place and exclusive ancestry are carried forward across assignments to *new*
reference bindings and across nested or recursive calls. A live result forbids conflicting
moves, mutation or access that bypasses an exclusive ancestor (DUR-O002). A shared
result derived from an exclusive input cannot shorten the exclusive guarantee while the
shared result remains live. After last use, other ordinary access is permitted when no
other loans conflict. Unrelated borrowed arguments do not inherit the result lifetime.

DUR performs these checks without Cargo or rustc. The backend gives exactly the
annotated input and the result a common named Rust lifetime; unrelated input references
are independently elided. No new runtime or reference storage semantics are introduced.
The slice does not support reference rebinding, multiple possible origins, returning
exclusive references, borrowing fields, references inside aggregates, raw pointers,
general region polymorphism or a lifetime-bearing ABI.
