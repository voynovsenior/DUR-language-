# ADR 0102: shared scalar record projection lifetimes

Status: bounded extension of ADRs 0018, 0028 and 0043 in ordinary native DUR.
This does not freeze general regions or a lifetime-bearing ABI.

A free function may take a scoped `ref Record` parameter when the
resolved, non-generic record contains only int/bool leaves (possibly
in nested records). Its fields are read-only through this parameter.
A caller can supply `ref named_record` or forward an existing shared
record parameter. The reference cannot be stored in a local or aggregate,
returned as a whole value, made exclusive or inferred as a generic type.

A shared `ref int` or `ref bool` result may declare
`from parameter.child.field`. The path is checked against the exact
borrowed record type, must end in the declared scalar, and has at most
eight components. Every syntactic return must derive from exactly that
parameter and that path, including returns through checked relays and
other projected calls. Lexical shadowing, a sibling field of identical
type, another parameter, and a local owner are not alternatives. An
unrelated borrowed input never inherits the result's lifetime.

Inside the checker, exact field provenance is separate from the
conflicting access footprint. At the caller, a live projected result
conservatively retains the whole shared aggregate input loan until its
last use. Even disjoint mutation of that input must wait; the current
safe native ABI does not expose a shorter field-only footprint. This
conservative rule is specific to calls borrowing the whole record, not
to an ordinary direct `ref record.field` initiated by the caller.

Rust emission ties the exact input and output to one lifetime. It
evaluates the original checked return expression once, then projects
from the compiler's preserved input reference. This keeps calls and
traps in order without extending a temporary reborrow, and is justified
by exact path identity, not merely by a common root. No mutable record
reference, aggregate loan storage, arbitrary path expression,
freestanding, VM, separate scalar provider or external ABI is admitted.
