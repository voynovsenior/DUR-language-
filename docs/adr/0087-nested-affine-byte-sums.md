# ADR 0087: nested affine byte sums and local record fields

Status: bounded extension of ADRs 0065 and 0081 in the ordinary native
profile; not general ownership, lifetime inference or a stable ABI.

`Option` and `Result` may nest at most 16 levels over `own Bytes` and
the builtin Copy atom types. If any leaf owns bytes, the entire static
type is affine regardless of its current tag. Binding, passing, returning,
matching and propagating such a value use ADR 0081's explicit whole moves.
A match arm initializes a fresh payload place. If that payload is itself
affine, consuming it in another match requires an explicit move. This
also holds in a loop and on a path that just handled an empty tag. A
failure payload transferred by `?` must be exactly the enclosing error
type, including its nested shape.

An affine sum is also an admissible field of a **local** affine record.
A record that contains one is non-Copy, transitively through enclosing
record fields. `move packet.body.part` consumes the named affine sum
field, without reading or invalidating disjoint siblings. The same field
can be restored by assignment through a mutable root. The right side
evaluates first; rewriting a moved field never revives a wholly moved
root. Borrowing the wrapper (or a value within a tag) in place is not
admitted. A consuming match can expose an owned byte payload to the
ordinary, checked byte borrowing and return-origin rules.

The logical width is one cell for an owned byte wrapper or a Copy
atom; Option adds a tag cell to its payload, and Result adds a tag
cell to the maximum width of either alternative. Record and function
frame limits charge the full recursive width. This is not a byte layout.

Nominal, array and reference types cannot be leaves of these affine
sum shapes. This does not change admissible Copy-only standalone sums
over named enums. Affine user-enum payloads, affine generic inference,
whole affine record parameters or returns, reference projections into
tags and deterministic/VM/freestanding/C ABI admission are still excluded.
Native lowering uses safe Rust without implicit clone or new drop hooks.
