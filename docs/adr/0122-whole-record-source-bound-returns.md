# ADR 0122: source-bound whole-record reference returns

Status: bounded extension of ADRs 0102, 0107, 0112 and 0117 in ordinary
safe native DUR. It is not a general region system or a stable ABI.

`ref R share(ref R p) from p { return p; }` and
`mut ref R relay(mut ref R p) from p { return mut ref p; }` can return
the whole loan of a named input. The declaration requires an explicit,
unprojected `from` parameter with the same resolved nominal record,
including its defining module and exact materialized type arguments.
Only the existing int/bool-leaf loan layouts qualify. A shared return
can use a shared or exclusive parameter, but its expression must produce a
shared loan; an exclusive return requires an exclusive input and expression.
There is no implicit upgrade or same-layout conversion.

Every syntactic return must point to the exact declared input's whole
place. Aliases, conditional returns, and checked function relays may
preserve that identity. Another input, local or shadowed owner, different
layout, or projected subrecord does not satisfy it. Native lowering
evaluates the original checked return expression once before yielding from
the preserved input with its declared loan kind. Calls, effects and
traps are not erased by the origin proof.

At a call, live returned loans retain the entire input's guard, including
an exclusive guard behind a shared result. The guard follows named and
projected descendants through their last actual use. Other inputs are not
retained by the result unless independently borrowed. Exclusive record
parameters follow the same conservative purity contract as other
exclusive input references.

This adds no record references in aggregate storage, direct field writes
through record references, references to projected subrecords, inferred
generic loans, abstract lifetimes, portable, freestanding, separate-provider,
or foreign ABI support.
