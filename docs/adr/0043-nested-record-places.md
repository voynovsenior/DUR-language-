# ADR 0043: bounded nested Copy records and scalar place paths

Status: DUR Next development extension to ADR 0039, not consensus or ABI
admission. This extends the one-field form without changing named loans.

A record field can be another explicitly named record type. Declaration order
does not matter; declarations are resolved before layout validation. Cyclic
containment is forbidden, even if a type is never constructed. A record has
at most 32 direct fields, 8 record levels (one for a record with no child
records), and 256 transitive scalar cells. A scalar or existing Copy handle
counts as one, a scalar array counts by length, and an empty record counts
as one. Repeated fields of the same record type each contribute their full
size. Existing function frame accounting uses the transitive sizes and
retains its 512-cell limit. Type visibility applies to every field in a
scoped project. Enums, owned values, reference fields, and reference-bearing
aggregates are not added as record fields.

The grammar of a borrow operand extends a bare identifier with up to 8
named components, e.g. `mut ref job.left.state.count`. Each intermediate
component must be a record, and the final one must have type `int` or
`bool`. The operand borrows the actual field of a named binding; a
mutable borrow still requires a mutable root. Indexes, temporary bases,
arbitrary dereference projections and a projected `from` contract are
not added. A borrowed scalar parameter or a scalar relay result retains
its one checked origin as in ADR 0028; a local field cannot escape by
passing through a relay.

Two places overlap exactly when they share the same root binding and one
field path is a prefix of the other (including equality and the empty
path of the whole record). A read of `job.left.state` therefore overlaps a
live exclusive loan of `job.left.state.count`. A read or loan of a
different sibling path does not; a whole-record assignment overlaps every
loan of its fields. Copying out a subtree creates a new root, but reading
that subtree for the copy is still checked. Native generation emits safe
Rust references to the full field path; it does not read or copy ancestors
as independent expressions.
