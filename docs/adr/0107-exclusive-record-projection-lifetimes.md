# ADR 0107: exclusive scalar record projection lifetimes

Status: bounded extension of ADR 0102, for ordinary safe native DUR only.

An ordinary function may take a scoped `mut ref Record` parameter for
the same non-generic int/bool record shapes admitted by the shared rule.
A caller acquires it from a mutable named record or reborrows an existing
exclusive parameter. A shared record parameter cannot be upgraded. As
with a shared record parameter, a whole record loan cannot be retained in
a local or aggregate, returned, or inferred as a generic type.

Through an exclusive parameter, `mut ref input.child.field` permits a
scalar reborrow and a write through the resulting named scalar reference.
A shared parameter is read-only. Direct field assignments through record
reference parameters are not added; writes in this slice use scalar
references. Shared reborrows do not create exclusive rights.

A `mut ref int` or `mut ref bool` result may declare
`from input.child.field` where `input` is an exclusive record parameter.
A projected shared result may use either kind of record parameter.
The result must match exactly the named parameter and scalar path, through
aliases and source-bound calls, on every syntactic return path. Neither a
different field nor local storage can satisfy the contract.

Across the call, an exclusive aggregate input conservatively guards the
whole input until the last use of the projected result, even if the
projected result is shared. Independent direct access cannot bypass an
exclusive ancestor; a live scalar result does not free a sibling field
for another mutable loan. The checker distinguishes this access footprint
from exact path identity and does not tie unrelated parameters to the
result. Direct caller field loans from an owned record retain their
existing disjoint-field behavior.

The native lowering evaluates the checked return expression once,
ends its temporary reborrow, then emits the same declared projection
from the preserved input with the declared reference mutability.
No arbitrary region relationships, whole-record reference returns,
record loan storage, portable VM, deterministic, freestanding, separate
provider, or foreign ABI behavior is admitted.
