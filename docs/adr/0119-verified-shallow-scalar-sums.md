# ADR 0119: verified shallow standard scalar sums

Ordinary native emission may lower `Option<T>` and `Result<T,E>` into
verified control flow when every payload is one of `int`, `bool` and
`float64`. A supported sum is a Copy value: whole locals, arguments,
returns, and fields of otherwise eligible Copy records keep their exact
type and tag. This does not admit nested sums or payloads with ownership,
references or user-defined sums. These keep their existing checked source
behavior. ADR 0124 separately extends this IR to shallow scalar `?`.

A constructor evaluates its payload once before constructing the tagged
value. A match evaluates its scrutinee once, chooses exactly one of its
two exhaustive arms, and introduces only that arm's scalar payload, if
present, as an initialized scoped binding. The renderer emits a native
exhaustive Rust match, not a tag-dependent read of a possibly missing
value. The verifier checks the exact sum shape, constructor payload,
distinct outgoing arms, edge-specific typed stacks and definite
initialization at joins. Neither the payload binding nor the tag
dispatch adds a tick to the existing match-statement tick.

For the bounded ordinary projection, a sum contributes two structural
cells (a tag and one scalar payload), including a None or a sum field
inside a bounded record. Local, stack, constructor, projection, and
call-return accounting share that same width. These are compiler
structural limits, not guarantees about platform ABI layout or measured
machine stack use.

Explicit deterministic native and its provider interface/ABI remain
int/bool only. C ABI, VM, freestanding, wire and other older profiles
are unchanged. This improves bounded ordinary verified IR coverage; it
does not establish general tagged, ownership or stable-release proof.
