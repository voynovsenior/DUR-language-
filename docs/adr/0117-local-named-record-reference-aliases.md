# ADR 0117: local named record reference aliases

Status: bounded extension of ADRs 0102, 0107 and 0112 in ordinary safe native
DUR. It does not define general lifetime parameters, a stable ABI, or broader
record eligibility.

An initialized local can bind `ref Record value = ref owner;` or
`mut ref Record value = mut ref owner;`, including concrete nominal
instantiations with transitive int/bool leaves. The same operations can
reborrow existing record parameters or locals. A bare existing reference of
exactly the declared type also reborrows: an exclusive alias is not a Rust
reference move or duplicate. Declaration is the only initialization; these
aliases cannot be rebound, and `mut ref` refers to pointee access, not
binding mutability. A shared alias cannot be upgraded.

The loan retains its original lexical owner and exact field provenance, not
the alias name or apparent field type. Projecting an int/bool field, or
calling a function with a source-bound projected result, can use such an
alias. Last-use analysis retains an overlapping parent guard for a live
descendant even after the alias's final textual use, including through
scope/branch joins. The whole-record conflict footprint stays conservative;
borrowers must wait to mutate any overlapping sibling, and an exclusive
ancestor is not bypassed by making a shared alias. The original owner or
parent loan can be used again after the relevant last use.

A scalar reference returned through a local alias is legal only when every
return has exactly the declared parameter and field origin. A local owner,
shadow, sibling path, or different parameter is not that origin. There are
still no whole-record reference returns, aggregate storage, direct write
through a record alias, arbitrary field-to-record borrows, generic loan
inference, or portable, freestanding, separate-provider, or foreign ABI
support. Scalar writes through explicitly projected exclusive references
remain supported.
