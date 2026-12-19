# ADR 0109: fixed scalar arrays inside verified Copy records

Ordinary native IR now includes fixed 1–64 element int, bool and float64
arrays in otherwise supported nested Copy record layouts. A field retains
its exact element type and length; record construction, projections, local
values and by-value calls preserve the full nominal layout. The verifier
uses the existing checked array index operation after projecting an array
value. Source evaluation order is unchanged, including any constructor
trap before an index trap.

Simple assignment may replace a whole fixed scalar array field of a
mutable Copy record with the exact same type and length. It stores a
Copy value after evaluating the RHS once, with existing projected loan
checks. Numeric compound assignment of an entire array remains rejected.
The later ADR 0114 covers indexed writes through a projected record field.
Standalone local-array indexed writes retain their previous semantics.

Array fields contribute their element count to the existing transitive
256-leaf record limit, not one cell. The 512-cell renderer admission cap
counts that width for slots, constructed values, call results and each
materialized array field projection on a verifier's first visit. A
function above the renderer cap retains the checked AST backend.
These are structural limits, not machine stack or runtime measurements.

Executable AST-reference fixtures now force fallback using a Copy
Option field, not an array field; tests inspect the selected backend
rather than assuming those programs use different code generation.
Explicit deterministic native admission, C ABI, freestanding, VM and wire
formats are unchanged. This does not close the stable IR/resource gates.
