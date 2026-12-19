# ADR 0149 — Bounded typed immutable vectors

Status: 2.1.5 development; not a stable conformance claim.

`Vec<T>` admits the concrete Copy element types `int`, `uint64`,
`float64`, `bool` and `char`. The current prelude supports
`vector_new<T>()`, `vector_len(v)`, `vector_push(v, value)`,
`vector_get(v, signed_index)` and `vector_set(v, signed_index, value)`.
Pushing returns a new vector. Getting returns `Option<T>`, and setting
returns `Option<Vec<T>>`; invalid indexes, including negatives, return
`None` with no replacement. Older values remain unchanged.

Typed vectors share the existing immutable word-vector arena: up to 4096
elements and a shared limit of 4096 nonempty versions, also bounded by
1 MiB of arena payload. Each vector update records one word change; it
does not copy the history. Typed reads have a total budget of 1,048,576
visited versions per host execution thread. Exhausting resource limits
traps; an invalid index does not walk history. There is no host I/O
authority, pointer access, external observer, or mutable alias. The
existing IntVec functions and compatibility behavior remain unchanged.

Concrete typed vectors are ordinary native values only. Nested and
generic-parameter element types, variable-length arrays with shared mutable
references, general tuples, ABI interchange, and deterministic-source/VM
admission are outside this development slice.
