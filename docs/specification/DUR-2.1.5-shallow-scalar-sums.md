# DUR 2.1.5: shallow scalar standard sums in ordinary verified native IR

Partial rule inventory for constructors, matching and by-value transfer
in [ADR 0119](../adr/0119-verified-shallow-scalar-sums.md). The
[general source rules](DUR-2.1.5-standard-sums.md) still govern other
legal payload shapes and propagation. Postfix `?` is not part of this
tranche. No wire format or complete stable profile is specified here.

### `DUR-ISUM-SHAPE`

An ordinary verified sum has one of three `Option<T>` payload types or
one of nine ordered `Result<T,E>` pairs, using exactly `int` (including
`int64`), `bool` and `float64`. A supported sum retains its complete
family and exact ordered types, even when its current tag does not use
one of them. There is no implicit choice or conversion based on the
current tag. Positive fixtures execute both tags of every shape.

### `DUR-ISUM-CONSTRUCT`

Constructors name the concrete shape and a tag belonging to it.
`Option::None` supplies no payload, `Option::Some` supplies its one
declared payload, and `Result::Ok` and `Result::Err` each supply their
own declared payload. The payload must have the exact expected type.
Evaluate it once before constructing the tagged value.

### `DUR-ISUM-MATCH`

A match evaluates its scrutinee once. It requires exactly one arm per
tag, with the appropriate family, tag and payload arity. Its constructor
types determine each payload binding independently. An initialized
payload exists only in its selected arm, is immutable, and may shadow an
outer name without overwriting it. The arm's binding is unavailable at
the join or to another arm. Dispatch is independent of written arm
order. Unselected arms do not evaluate.

### `DUR-ISUM-COPY`

A shallow scalar sum is Copy. Locals, by-value parameters, returns, and
fields of otherwise eligible Copy records preserve the exact shape,
tag and payload. Reassigning a mutable Copy record binding does not
change a separately copied record. Calls between checked AST and
verified IR use this same value convention. These rules do not give
a portable byte layout or an alias of record storage.

### `DUR-ISUM-ORDER`

Constructor and scrutinee traps precede any arm evaluation. Only a
selected arm's own traps can be observed after dispatch. The dispatch
and initialization of its payload add no fuel beyond the match
statement and the source statements, function entries and loop tests
that execute. An executable one-million-tick witness includes a
scrutinee call and a separate constructor payload call, and checks
both that exact boundary and one additional lexical-block tick in
both native renderers.

### `DUR-ISUM-ADMISSION`

This subset concerns ordinary native lowering. An otherwise valid
nested sum or sum containing a nominal record can still pass source
checking; the scalar-sum constructor and dispatch rules above do not
make such shapes eligible for this lowering. The deterministic native
profile, provider boundaries, freestanding, C ABI and portable VM
formats are unchanged. Lowering in these tests is observed, not
inferred from a successfully compiled program.

### `DUR-ISUM-BUDGET`

Every shallow sum has two structural cells, one for its tag and one
for its scalar payload, even `None`. A record field contributes the
same two cells to its containing record; an eligible record remains
bounded by 256 transitive cells. The ordinary verified renderer's
separate 512-cell per-function ceiling counts aggregate local and
parameter slots, live block-entry operand cells, constructors, whole
reads, call results and each materialized aggregate projection. A
projection is counted once per static operation, not per verifier
revisit. These are structural limits, not native machine stack or
runtime byte costs. An otherwise valid function at 513 falls back to
checked AST and does not disqualify another eligible function.

Run `python3 tools/release/native_draft215.py --tranche shallow-scalar-sums --compiler /path/to/dur-next`.
It runs exact toolchain-free diagnostics through source and package
entry points, and builds and executes native debug/speed programs.
`cargo test --locked --test shallow_scalar_sums215` independently
observes both renderers, including the scalar shape matrix, exact
512/513 mixed-cell boundary and runtime fuel, in debug, speed and size.
This is development evidence, not release authorization.
