# ADR 0025: explicit exclusive Bytes return origin

Status: bounded DUR Next development profile, extending the explicit shared return
profile in ADR 0018. This ADR does not declare stable ownership, memory semantics or ABI.

```dur
mut ref Bytes relay(mut ref Bytes source) from source {
    return mut ref source;
}
```

A free function may return `mut ref Bytes` only with a `from PARAMETER` suffix
that names one exclusive `mut ref Bytes` parameter of the same function.
A shared, owning, non-reference or unknown parameter cannot be the origin of an
exclusive result. All syntactic return paths must type-check; each returned
exclusive loan must originate from that resolved parameter, directly or through
a checked reborrow or origin-preserving call. A naked `return source;` of a mutable
reference is such a reborrow; it does not transfer a reference independently of its origin. A same-named local has a different
place. Returning a reference whose origin is a new local owner or another
parameter is rejected (DUR-O005). A shared reference cannot be upgraded by
returning it with an exclusive result type.

Call inputs are evaluated left to right with ordinary loan conflict checking.
On return, the result inherits the declared input's owner and exclusive ancestry.
The returned loan keeps conflicting moves and incompatible accesses to its owner
or a suspended ancestor invalid while the result is in use (DUR-O002). Other
input loans end at the call boundary unless independently kept alive; an input
unrelated to the result's origin does not inherit the result lifetime. Once the
returned loan has no further uses on a path, ordinary subsequent access is
permitted there if no other live loan conflicts. The checker applies these rules
to the resolved control-flow graph without running Cargo or rustc.

The native Rust backend models the result and precisely its declared origin
with a shared *lifetime parameter*, while preserving exclusivity of the reference
type itself. The same Rust lifetime name does not bind unrelated input references.
Checking the DUR program must not rely on Rust's compiler as a substitute for
these front-end checks.

This extends the explicit source-bound Bytes slice only. Arbitrary lifetimes,
multiple or inferred result origins, reference rebinding, projected places,
partial moves, references stored in aggregates, raw pointers and a
lifetime-bearing foreign ABI remain outside the profile. It supersedes only
ADR 0018's exclusion of exclusive returned Bytes references; the shared-return
rules and restrictions remain in force.
