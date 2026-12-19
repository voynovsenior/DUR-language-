# ADR 0048: definite initialization of deferred byte owners

Status: bounded DUR Next development extension to ADR 0011, not a
general uninitialized-binding facility and not a deterministic/ABI feature.

A mutable, named local of exactly `own Bytes` may omit its initializer:

```dur
mut own Bytes packet;
if (incoming) {
    packet = own_bytes(bytes_from_hex("2a"));
} else {
    packet = own_bytes(bytes_from_hex("00"));
}
return bytes_get(borrow_bytes(ref packet), 0);
```

The declaration creates an empty ownership slot, not an empty byte buffer.
It does not allocate or provide a default value. A whole assignment with
an initialized `own Bytes` right-hand side initializes the slot. The right
side is evaluated before the assignment, so a failed/trapping evaluation
does not initialize it. The assignment, move, loan and reinitialization
rules for an initialized owner are unchanged.

A move or explicit loan requires an initialized owner on every incoming
path. The checker tracks possible absence on its existing ownership CFG:
a deferred declaration starts an uninitialized instance even on loop
re-entry, a move leaves a moved slot, and a successful whole assignment
clears both possibilities. A branch that terminates cannot contribute to
a later join; short-circuit and loop paths that continue do contribute.
The analysis does not assume that a condition is always true, even for
a constant condition. A lexically shadowing name has its own slot.

DUR-O006 reports an access before definite initialization. DUR-O001 still
reports a use reachable after a move. When both witnesses exist, the
analysis reports one actual witness. The same analysis budget applies.

The ordinary native emitter uses a safe Rust local of the existing
`OwnBytes` type with no initializer; safe Rust checks initialization and
drops only initialized instances. The feature adds no raw memory access,
partial initialization/moves of aggregates, field or global declarations,
uninitialized references, or deferred locals of other types. Scalar
deterministic, C ABI and freestanding profiles reject this statement.
