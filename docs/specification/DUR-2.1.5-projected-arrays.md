# DUR 2.1.5: fixed scalar arrays reached through Copy record fields

Partial rules for ordinary native source and package execution, supplementing
[ADR 0114](../adr/0114-verified-projected-array-element-writes.md), the
[standalone scalar array rules](DUR-2.1.5-scalar-arrays.md) and the bounded
[nominal record rules](DUR-2.1.5-copy-records.md). No broader borrowing,
layout, deterministic execution, foreign ABI or stable release is specified.

### `DUR-PARRAY-DOMAIN`

An ordinary projected write names a mutable owned Copy record local and
one or more declared fields ending in a fixed scalar array, followed by
one final index. The index is an int. Assignment replaces an item of the
array's exact scalar type; compound assignment requires int or float64
elements. The array can also have bool elements for simple stores.
Function parameters have immutable bindings here. A record owning Bytes
is not an eligible store root. No automatic dereferencing, intermediate
index, multidimensional array or implicit scalar conversion is added.

### `DUR-PARRAY-READ`

A read may project from a local or from an exact nominal record value
returned by a function. Evaluate its full array operand, including earlier
record/array initializers, before evaluating the index. The index is
zero-based and must be less than the array width; a negative index also
traps. An operand trap takes priority over an index trap, and an index
expression trap takes priority over a bounds trap for that index.

### `DUR-PARRAY-WRITE`

A store evaluates its signed index once and checks bounds before running
the RHS. A compound store captures the old element once after bounds and
before the RHS. It applies the existing checked arithmetic after the RHS
and performs the store only on success. A simple store does not load the
old element. Nested lexical scopes do not change this ordering. In
particular, local RHS reads of the target or of a sibling use ordinary
value semantics and are not held behind a mutable borrow of the array.

### `DUR-PARRAY-COPY`

Mutation changes only the target element. Other elements, sibling fields
and independently copied records retain their prior values. Named paths
use the exact nominal field layout rather than coincidentally equal field
shapes, including for a record returned by an explicitly imported module.

### `DUR-PARRAY-LOANS`

The checker handles a projected store at the whole named array field
path, not as a loan of one index. A live shared or exclusive scalar loan
of a non-overlapping sibling does not block the store; it does not
authorize a whole-record copy through a live exclusive loan. This does
not admit a direct array-field or array-element reference, or a record
parameter loan whose layout contains an array.

## Runtime observations

Verified IR and checked AST must agree on values, first traps, and native
statement fuel. Projecting an array, guarding its offset, taking its prior
value, and writing the result add no fuel beyond the statement, function
entry, loop test, and enclosing statements that were actually executed.
The independent test counts exactly one million ticks and adds one block
to check the first exhausted tick; it proves which renderer selected each
function. These counts do not price a portable VM instruction.

A later host storage call cannot run ahead of index evaluation and
bounds. A durable file created by the index callback remains after bounds
fail. Likewise, a successful RHS storage effect is not rolled back by
subsequent checked arithmetic failure: ordinary hosted native scope is
not the transactional DUR3 profile. The storage test runs a real emitted
executable under isolated, caller-supplied temporary directories and
checks the entire file set and bytes, including an untouched sentinel.

Run `python3 tools/release/native_draft215.py --tranche projected-arrays --compiler /path/to/dur-next`.
It runs exact toolchain-free diagnostics and real debug/speed native
binaries. Run `cargo test --locked --test projected_arrays215` for the
renderer, fuel, storage and deterministic-entry-point witnesses. The cases
are explicitly partial, not a frozen full-spec inventory.
