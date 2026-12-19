# ADR 0137: infer local binding types from checked initializer expressions

The optional local annotation `auto` means the exact static type of the
checked initializer. Declarations otherwise keep ordinary local scope,
assignability, initialization, resource-cell, ownership and borrow
rules. No implicit cast or uninitialized `auto` binding is admitted;
parameters, returns, fields and exports still require explicit types.

The checker records inferred types by resolved function and source
position, then materializes them before ownership validation, profile
admission and backend generation. Source positions from different
linked modules cannot collide. This is DUR checking, not Rust
inference; the selected type is the same at check, run, C ABI and
provider boundaries. A profile still rejects an inferred type it does
not admit when spelled explicitly.
