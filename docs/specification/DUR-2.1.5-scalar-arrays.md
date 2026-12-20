# DUR 2.1.5: fixed scalar arrays and verified native execution

Partial rule inventory for the ordinary native profile in
[ADR 0084](../adr/0084-verified-native-scalar-arrays.md) and
[ADR 0089](../adr/0089-verified-indexed-array-mutation.md), with the exact
item set recorded in [ADR 0207](../adr/0207-fixed-array-scalar-width-contract.md).
It specifies
one-dimensional arrays, not general aggregates or an ABI.

### `DUR-ARRAY-SHAPE`

An array has exactly 1–64 elements of one scalar type: any ordinary
signed or unsigned integer width (including the `int` spelling for
`int64`), `float32`, `float64`, `bool` or `char`. Its type preserves both item type and
width. Zero-length, oversized, mixed-type and non-scalar arrays do not
qualify. Arrays do not have implicit element conversions or scalar equality.

### `DUR-ARRAY-LITERAL`

An array literal has one or more expressions and can have a trailing comma.
Every item must have the same admitted scalar type. Items evaluate once
from left to right, including items not selected by a later index.

### `DUR-ARRAY-COPY`

Inputs, outputs and locals use exact shapes for by-value array transport
and whole-array copying. Whole-array assignment is allowed to a mutable
binding of the same type and width. A reassignment leaves other copies
unchanged.

### `DUR-ARRAY-MUTATION`

Projected element stores through Copy records are described in [ADR 0114](../adr/0114-verified-projected-array-element-writes.md), outside this tranche.

A mutable local fixed scalar array can admit an indexed store to the
verified renderer under the same projection cap. Evaluate the signed
integer index once and check its bounds before evaluating the RHS.
A compound assignment captures the old scalar immediately after the
bounds check, applies checked scalar arithmetic after evaluating the
RHS, and stores only if all steps succeed. The store preserves other
elements. The checked offset is bound to the target local and cannot
escape the mutation. This does not add runtime ticks or enable array
writes to immutable bindings, in deterministic IR, or through a new
foreign interface.

### `DUR-ARRAY-INDEX`

A read takes an int index and yields one scalar item. Indexing another
kind of value is an error. At runtime the inclusive lower bound is zero
and the exclusive upper bound is the array width. Negative or oversized
indexes trap instead of reading. The entire array operand is evaluated
before evaluating the index; its bounds check is later than either
operand's evaluation or trap.

### `DUR-ARRAY-GET`

`array_get(array, index)` accepts any fixed scalar array shape admitted
above and an `int` index. It returns `Some(item)` for a valid
element position and `None` if the index is negative or at least the width.
The operands evaluate once, array before index, including when invalid
coordinates produce `None`. This is a read of a copied scalar and
does not borrow, move, or allocate a host arena value. The checked
trapping `array[index]` operator is unchanged. The resulting `Option`
participates in ordinary matching and postfix propagation. Separate
deterministic profiles and C/portable ABI array restrictions are unchanged.

### `DUR-ARRAY-LENGTH`

`array_len(array)` returns the declared width as an `int` after
evaluating the fixed scalar array operand exactly once. It accepts
the same array item types and length domain as `array_get`, not a
tuple, slice, vector or scalar. A trap in the operand propagates even
though the result width is known statically. An unvisited
short-circuit operand is still not evaluated. This operation adds no
host capability or new deterministic/C ABI support.

### `DUR-ARRAY-ADMISSION`

The ordinary frontend checks exact item/width rules before selecting a
native renderer. The restricted deterministic frontend/IR does not
admit array declarations, values or indexing, even in unused helpers.
C ABI, freestanding targets and VM wire formats are not extended by
the ordinary array IR feature.

### `DUR-ARRAY-PROJECTION`

The verified block renderer admits at most 512 explicit array element
cells per function: the sum of local and parameter array cells, array
cells on each block-entry operand stack, and every literal, local read
and call result producing an array in the graph. The maximum is
inclusive. An over-limit function falls back to the checked AST rather
than rejecting the program; other functions can still use verified IR.
This is not a host stack/RSS bound or a change to runtime ticks.

Paired runtime fixtures use a 64-cell parameter and seven full-array reads
for exactly 512 projected cells. An otherwise identical helper adds one unused
one-cell array parameter for 513 cells. Both accept the source; a valid
index returns 42 on both paths, and index 64 produces the same bounds trap
and no standard output on both paths. The trap is an execution observation,
not a source rejection for exceeding the renderer budget.

The stable-format fixtures exercise the source and package CLI, including
exact type/load diagnostics with an empty PATH and real debug/speed
binaries. Run `python3 tools/release/native_draft215.py --tranche scalar-arrays --compiler /path/to/dur-next`.
The separate `cargo test --locked --test fixed_arrays215` lane checks
actual renderer selection across all 15 distinct scalar item types (both
`int` and `int64` spell the same type), negative deterministic admissions, and
debug/speed/size execution against forced checked-AST witnesses.
Neither is release authorization.

The `plan-native-json` development command exposes the actual renderer
choice without emitting code or calling the host toolchain. An
`aggregate-projection-limit` observation means fallback, not refusal
of ordinary source checking.
