# Genesis proposal: closed fieldless enum roots in IR8

Accept a nominal enum with two through eight distinct fieldless constructors
(maximum eight such declarations per module). In an ordinary scalar function,
the first statement explicitly binds one root to a constructor. Its next
statement may choose between two new constructors by assigning the mutable
root in both arms of a scalar if/else. The final statement matches that root,
with one scalar return per arm. Arm order and an exhaustive final wildcard
follow the existing DUR frontend. Every declared enum must participate.
No payloads, generic enums, numeric casts, enum ABI, or external tag inputs.

The original program passes ordinary type/ownership checks **before** its AST
is transformed. Each constructor becomes its declaration-order index in an
ordinary i64 local. The existing conditional-join pass performs a selecting
assignment. The terminal match compares only the private tag, in source arm
order; the last arm is unconditional after coverage is checked. No arm return
is evaluated eagerly. Trap and overflow handling of scalar returns are unchanged.
The resulting scalar program is checked again. Existing IR8 validation,
serialization and backends are unchanged. Fuel describes lowered IR8 operations.
Recovered source is scalar; it does not reconstruct the nominal declaration.
This profile is not a proof of arbitrary enum program equivalence.
