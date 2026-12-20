# DUR 2.1.5: nominal scalar Copy records in ordinary native IR

Partial rule inventory for [ADR 0094](../adr/0094-verified-native-copy-records.md)
and [ADR 0099](../adr/0099-verified-nested-copy-records.md). Its scope is
construction, reads, and by-value transfer of ordinary native scalar-only
Copy records. It does not specify field mutation, ownership of byte values,
general aggregates, or a foreign or wire layout.

### `DUR-RECORD-LAYOUT`

The verified Copy layout is a named record of 1–32 fields whose complete
field types are int (including int64), bool, float64 or another eligible
Copy record. Nesting must be acyclic, at most eight record levels and
at most 256 transitive scalar cells in each record. Dependencies are resolved
before emission, including when a parent is declared before its child.
These are bounded source/IR layout rules, not Rust or C byte sizes.

### `DUR-RECORD-NOMINAL`

Nominal identity includes the resolved declaration and, where applicable,
its exact concrete generic type arguments. The declaring module is part of
the identity. Equal-looking fields do not make separately declared records
interchangeable. Copying, passing or assigning a value preserves that identity,
including when a field itself holds a record. There is no structural equality
for these record values.

### `DUR-RECORD-LITERAL`

A named literal specifies each declared field exactly once with its proper
type, independent of declaration order. The initializer expressions are
evaluated once in their written order, including at each inner literal.
An earlier initializer trap happens before subsequent expressions, even
if the earlier field was declared later or is never projected.

### `DUR-RECORD-VALUES`

Eligible records are Copy values in local bindings, by-value parameters
and results. An exact whole value can replace the content of a mutable
binding without replacing prior copies. Calls can cross between the checked
AST and verified IR emitters without changing the nominal record convention.
A whole value is not a raw address or a host ABI contract.

### `DUR-RECORD-PROJECT`

Projection checks the exact input record layout and retrieves a declared
field, with the type recorded for that field. Projecting a nested record
materializes a value of its exact child type, not a flattened sequence of
the parent's scalar leaves. Reading a field of an unrelated or non-record
value, or naming a field that does not exist, is an error.

### `DUR-RECORD-ADMISSION`

The record IR renderer follows successful source checking and uses the
bounded scalar-only domain above. A valid program need not send every
function through this renderer: a non-IR operation can leave just the
affected function on the checked AST. Explicit deterministic CLI/IR
admission does not add records here. No C ABI, freestanding, VM or wire
admission is changed by this tranche.

### `DUR-RECORD-BUDGET`

The verified renderer admits at most 512 aggregate element cells per
function, inclusive. For a record use its transitive scalar cell count,
not its direct field count. The sum includes local/parameter slots, live
incoming block operands, constructed records, record local reads, record call
results and live projections materializing a child record. When arrays and
records appear together, their explicit projected cells share one allowance.
A re-visit of the same block does not double-count a static child projection.
Above the bound, the checked AST can still emit that function; others can
still use verified IR. This is not a machine stack, RSS, or runtime limit.

Run `python3 tools/release/native_draft215.py --tranche copy-records --compiler /path/to/dur-next`.
The tracked cases use exact toolchain-free diagnostics and real native
debug/speed executions through both source and package entry points.
`cargo test --locked --test verified_records215` also proves actual renderer
selection at both sides of the 512-cell boundary and checks explicit
deterministic rejection. Neither is evidence of full stable acceptance.

The `plan-native-json` development command exposes the actual renderer
choice without emitting code or calling the host toolchain. An
`aggregate-projection-limit` observation means fallback, not refusal
of ordinary source checking. The draft corpus exercises arithmetic traps on
the same two sides: both verified IR and checked AST report the same division
by zero with no output. That runtime trap is not a source rejection and does
not assert that extra projected cells are invalid.
