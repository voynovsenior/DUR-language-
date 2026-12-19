# ADR 0081: direct byte owners in Option and Result

Status: bounded extension of native ownership. This does not freeze general
ownership, generic lifetime, deterministic, VM, freestanding or ABI semantics.

`Option<own Bytes>` and `Result<X,Y>` with at least one direct `own Bytes`
alternative are affine. Any other Result alternative must be a builtin Copy
scalar or Copy runtime handle. A constructor consumes its payload value as
usual; wrapping a named owner therefore needs `move`. No implicit copy,
reference to the wrapper, nominal or nested affine payload, or inference
of an affine generic argument is added. A by-value parameter/return can
explicitly name one of these concrete wrapper shapes. All affine wrappers
remain inadmissible inside record fields, ordinary user enum payloads or
other Option/Result wrappers.

`move identifier` consumes the named wrapper even if its current tag has no
owned payload. It can transfer through an argument, return, local initializer
or assignment. An assignment to a mutable source creates a new initialized
value only after the right side is evaluated. A move of a moved source
is rejected on any reachable path (DUR-O001). No tag-based restoration is
implied. At a loop backedge, the usual definite-initialization rules apply.

A match consumes its affine scrutinee exactly once. For a known lexical
binding, write `match (move packet)`; calling an expressly typed producer or
using a constructor directly is also valid. Exhaustiveness and payload arity
are unchanged. An owning payload binding enters its arm as a fresh initialized
byte owner and observes ordinary move, lifetime, loan and shadowing checks.
For example, a loan of that binding cannot be returned as if it were a
loan of a caller parameter. If an arm does not move its payload, leaving that
scope drops the initialized wrapper. Copy arms do not give ownership of a
byte owner. Existing postfix `?` transfers the success payload or exactly
the matching early-return failure value; named scrutinees likewise need
explicit moves.

Native lowering uses safe Rust Option/Result. An explicit source move is
lowered as a by-value block even where Rust might otherwise avoid moving a
scrutinee without a bound payload. No destructor extension, memory erasure,
foreign layout, implicit clone, or raw access is promised.
