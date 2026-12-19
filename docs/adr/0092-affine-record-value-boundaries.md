# ADR 0092: affine record value boundaries

Status: bounded extension of ADRs 0054, 0057, 0065 and 0087 in ordinary
native DUR. This is not a general lifetime, generic payload or ABI guarantee.

A declared affine record may appear as an exact by-value function parameter
or result. A named record or affine record field must be explicitly moved to
produce a value. A record literal or a call result already produces a value
and may be used directly, including as a field initializer, argument or result.
There is no implicit copy, clone or generic inference of an affine record.
A parameter is a fresh initialized place in the callee; it does not borrow
the caller. Moving a field out of it and borrowing a still-initialized field
inside the call obey ordinary ownership rules. A loan of its storage cannot
be returned as a loan of a separate input parameter. A `from` contract cannot
name a by-value parameter as a lifetime origin.

`move record.child` can transfer an entire named affine subtree.
A move requires all descendants to be initialized on every continuing
incoming edge, and no overlapping live loan. The absence of that subtree is
tracked as a prefix: descendants and whole ancestors become unavailable as
values, but disjoint siblings remain usable. A whole assignment or a
matching subtree assignment through a mutable root can restore a moved
place. Assignment evaluates its complete right side before writing. A write
inside a moved ancestor cannot reconstitute it piece by piece. Initializing a
local from a returned value makes a fresh place on every loop iteration.

Safe Rust value lowering transfers an aggregate or a named field path
without adding a user destructor or duplicating a field. Compiler layout
limits and ordinary scope/drop rules continue to apply. A loan of the whole
record, general lifetime inference, wrapped or user-enum affine nominal
payloads, and deterministic/portable/foreign ABI admission are not introduced.
