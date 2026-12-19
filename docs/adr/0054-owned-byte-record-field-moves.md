# ADR 0054: partial moves of owned Bytes fields in local records

Status: bounded DUR Next development extension, not a general affine-type
feature and not admission to deterministic or external ABI profiles.

A non-generic record may own one or more direct `own Bytes` fields.
The record has no implicit copy, clone, whole-record move, or borrowing
operation. It can only be created as the matching record literal that
initializes a named local. All its fields must be initialized there.
Neither the record nor a reference to it may be stored in another
record, passed as a whole value, returned, or contained in a generic
or algebraic aggregate. Other records keep their existing Copy semantics.

`move record.field` consumes exactly one named direct owned Bytes field.
`ref record.field` and `mut ref record.field` use the existing byte-loan
types. `record.field = value;` restores that field, or replaces its
existing contents, when the root binding is mutable. An exclusive loan
also requires that mutable root. The assignment's right side is
evaluated before the write; it must itself produce an owned Bytes
value. All ordinary reference-escape and aliasing restrictions still
apply. Other field kinds keep their prior read and borrow behavior;
this does not add direct assignment or move for those fields.

A move leaves its field uninitialized. The ownership CFG rejects moves
and loans of that field unless every incoming path has initialized it.
A whole declaration in a loop starts a fresh lexical instance.
Disjoint sibling access does not overlap a field's move, write or loan.
A record's initialized fields are dropped at lexical exit by safe Rust;
a moved field is not dropped a second time. No unsafe access,
user-defined destructor, indexed move, nested owned-record field,
or escaping region is introduced.
