# ADR 0057: explicit whole-record transfer between locals

Status: extension of ADR 0054 in the bounded native development profile.

A declaration of a non-generic record with direct `own Bytes` fields accepts
either its full record literal or `move source`, where `source` is a named
local of exactly that record type. The transfer consumes that entire value:
any missing field on any reachable incoming edge, or any live conflicting
field loan, prevents the transfer. Restoring all individually moved fields
before the transfer is sufficient. Moving into an inner scope transfers
ownership to that binding; leaving the scope does not restore its source.

After a whole transfer, even Copy fields of the old source may not be read
or borrowed, and writing a single field cannot resurrect a consumed record.
A declaration evaluated on the next loop iteration starts a fresh instance.
The destination is fully initialized, has its own binding identity and may
be moved in turn. No clone is generated. The safe Rust backend drops only
the still-initialized owned fields, under the same conditions as ADR 0054.

This does not admit implicit copy, whole-record reassignment, whole-value
function parameters/returns, user destructors, aggregate borrows or a new
ABI. It claims neither general lifetime inference nor stable acceptance.
