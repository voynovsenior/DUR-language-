# ADR 0112: projected loans of concrete generic records

Status: bounded extension of ADRs 0047, 0102 and 0107, only in safe
ordinary native DUR.

An ordinary function may take a scoped `ref Slot<int,bool>` or
`mut ref Slot<int,bool>` using the same concrete nominal application
syntax as an owned record. Import resolution, type argument normalization
(including the `int64` alias), and materialization determine exactly one
record key. A similarly spelled record from another module, or a
different argument tuple, is not compatible. There is no inference of
a borrowed record template, structural conversion, or fresh set of
generic instances just for loans.

Eligibility is checked on the materialized record, not its template:
every transitive leaf must still be int or bool. A specialization with
a float, array, wrapper, reference or owning leaf has no record loan.
An uninstantiated template and generic enum likewise cannot be borrowed
as records. A non-generic enclosing record can contain such concrete
scalar records and project into their fields under the existing rules.

A returned scalar reference with `from input.child.leaf` is checked
against the exact instantiated record, bound parameter and field
path. Caller last-use and nonescape checks are unchanged. The entire
aggregate remains protected at the caller while a projected result is
live, even for a shared result from an exclusive parameter. For native
output, the reborrow helpers and lifetime are attached to the exact
concrete record symbol. No additional generic argument forms, local
record reference storage, abstract lifetimes, portable or foreign ABI
are introduced.
