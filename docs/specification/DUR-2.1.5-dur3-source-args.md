# DUR 2.1.5: portable transaction source and read-only invocation

Partial executable inventory for
[ADR 0091](../adr/0091-transaction-i64-relations.md),
[ADR 0096](../adr/0096-dur3-short-circuit-conditions.md),
[ADR 0106](../adr/0106-dur3-ephemeral-integer-locals.md), and
[ADR 0111](../adr/0111-dur3-readonly-argument-abi.md).
It specifies a bounded source and single-run CLI profile, not a consensus
protocol, host capability ABI, read-only batch interface, or stable release.

### `DUR-TRANSACTION-SIGNED`

A transaction `if` or `while` condition can compare two signed i64
arithmetic operands with `== != < <= > >=`. Arithmetic takes precedence;
the left operand evaluates before the right. The comparison itself does
not overflow, including at the signed endpoints. A relation is not an
ordinary integer expression and cannot be returned, assigned or chained.
Checked arithmetic traps in an operand remain observable.

### `DUR-TRANSACTION-LOGIC`

Conditions compose with `&&`, `||`, `!(condition)`, grouped conditions
and the Boolean leaves `true` and `false`. `&&` binds tighter than `||`,
and groups may change that relation. A nonzero integer leaf is true.
All operands are checked as source even if unreachable at run time.
Runtime evaluation stops at the first deciding operand; a skipped operand
does not trap or charge its own instructions. Executed routing instructions
still use the existing tariff. Conditions are not first-class values.

### `DUR-TRANSACTION-LOCALS`

An explicit `let int` or `let int64` declaration is an immutable
integer local with block visibility after its initializer. The initializer
runs once on each visit, with existing checked arithmetic and call
semantics, even if its value is unused. It can read an outer binding of
the same name; it cannot read the new binding before introduction.
Reads reuse its existing register without another slot or load. A nested
scope may shadow a binding; same-block duplicates, assignment to the
new local, escaped local use and more than 64 declarations are rejected.
Plain and mutable local declarations are not this profile's `let` form.

### `DUR-TRANSACTION-ARGUMENTS`

`run-dur3-args-v1` accepts two canonical D3S1 inputs whose slot counts
sum to the program's existing slot count, at most 256. The caller chooses
the persistent prefix and read-only argument suffix; either can be empty.
Success publishes only the updated prefix, never mutates either input,
and reports the returned i64 as a decimal JSON string. Arguments can be
used in public outputs; they are not confidential.

### `DUR-TRANSACTION-PREFLIGHT`

The verified wire is checked as a whole before execution. A malformed
argument snapshot or inconsistent total is a request error, not rollback.
Under read-only invocation, every store whose target belongs to the suffix
is rejected before metering, even on a dead branch or for an identity store.
The first such wire instruction is identified by its zero-based slot,
instruction number and byte offset. The ordinary full-state invocation
does not assign those slots the new suffix contract.

### `DUR-TRANSACTION-ROLLBACK`

A runtime trap rolls back all staged writes. An admitted run reports its
trap, wire instruction, byte offset and consumed fuel; no snapshot is
published, and an existing destination remains unchanged. Trap charging
and executed-branch metering use the existing DUR3 tariff. Successful
publication can feed the next invocation using the actual output file.
This is one-file publication and rollback, not a distributed transaction.

### `DUR-TRANSACTION-REPEAT`

An unconditional transaction `loop { ... }` has no implicit test.
Its body fallthrough and `continue` use a single existing jump to the
body's first instruction; `break` exits the innermost loop. A loop with no
reachable source break does not fall through. An empty loop is one charged
back edge and can only exhaust fuel, without committing. Transaction
arguments remain read-only and both explicit invocation paths use the
same control flow. Old loop-source commands do not admit this new form.
See [ADR 0204](../adr/0204-dur3-unconditional-source-loops.md).

### `DUR-TRANSACTION-UPDATES`

Adjacent `+=`, `-=`, `*=`, `/=` and `%=` are exact shorthand for
checked updates of a named mutable state slot. The current value is read
before the right operand is evaluated, and a store follows only a
successful operation. The read-only argument verifier treats them as
ordinary stores. Split operator spellings, assignments to immutable names
and unadmitted operators are rejected.

### `DUR-TRANSACTION-CHAIN`

An `else if` tail has the effect and metering of an explicitly nested
`if` in an `else` block. After a match, later conditions and their
bodies are skipped. Both shorthands preserve the wire format and do not extend
the earlier portable source commands. See
[ADR 0205](../adr/0205-dur3-compound-assignments-and-else-if.md).

### `DUR-TRANSACTION-LEGACY`

Legacy integer-only source and its selected golden DUR3 bytes remain
compatible. The new source syntax does not alter older DUR0/1/2 source
profiles, and verified DUR3 bytecode is not reinterpreted as an older
profile. The legacy full-state DUR3 CLI still publishes all slots and
prints the ordinary numeric result, as distinct from the read-only CLI.

Run `python3 tools/release/dur3_source_draft215.py --dur /path/to/dur`.
The tracked cases compare exact byte/JSON/diagnostic observations and
verify input immutability and output publication using the real portable CLI
with no Rust toolchain on PATH. State bytes are encoded independently.
The development native consensus workflow exercises these same vectors
on Linux x86-64 and AArch64 without changing the existing receipt schema.
Pinned metering fields describe these fixtures, not a source-level constant
fuel formula or a frozen all-program code-generation strategy.
