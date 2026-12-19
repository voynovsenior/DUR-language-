# ADR 0039: local loans of a single named scalar record field

Status: initial bounded DUR Next approach; no stable or consensus claim.
For nested Copy records and scalar paths, see the extension in
[ADR 0043](0043-nested-record-places.md).

A shared `ref r.f` or exclusive `mut ref r.f` refers to the actual field
of a named record local or value parameter, not to a temporary copy. Its
type is exactly `ref int`, `ref bool`, or the exclusive counterpart.
Exclusive access requires a mutable record binding. The ordinary rules for
reborrows, last use, and dereferencing scalar loans apply.

A place is identified by its lexical root binding and optional field name.
Two different fields of the same record are disjoint. A read of the whole
record overlaps every field; replacing the whole record overlaps every
field as a write. Reading an individual field overlaps that field but not a
sibling. Copying a record is a whole-record read and creates a distinct
root. Passing a value argument copies that value. These rules also apply
across branches, loop backedges, and nested calls.

Field-origin loans may be passed to an existing scalar-reference function,
including a relay: the caller keeps the original field identity. Inside a
callee, a borrowed return must still identify its declared scalar/Bytes
parameter exactly (ADR 0028); references to by-value record parameters or
locals cannot escape. There is deliberately no `from r.f`, borrowing a
whole record, deep projection, indexed projection, float loan, partial move,
or reference-carrying aggregate. This does not widen deterministic, ABI or
freestanding profiles. Safe native code borrows the actual Rust field; it
does not synthesize pointers or references to a copied field.
