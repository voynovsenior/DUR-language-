# ADR 0226: recoverable lookup in a legacy IntVec

Add a migration-friendly ordinary prelude operation
`try_vec_get(IntVec, int) -> Option<int>`. It shares the same index
validation and immutable history walk as the existing `vec_get`.
Invalid coordinates return `None` with no history mutation. The
existing verb still traps with its original message for such
coordinates. Internal handle failures are never converted to an
ordinary missing value.

The new operation is additive for the bounded legacy collection.
There is no change to typed-vector APIs, value layouts, host
authorization, deterministic admission or external ABI. Pure code
may read a snapshot, but evaluating any arguments retains its usual
effects, traps and control-flow behavior.
