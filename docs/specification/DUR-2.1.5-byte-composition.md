# DUR 2.1.5 draft: raw byte comparisons and search

These ordinary hosted operations take two immutable `Bytes` handles and
need no filesystem, network or console authority. They do not decode
UTF-8, change either value, or allocate a result in the arena.

### `DUR-BYTECOMP-COMPARE`

`bytes_eq(a,b)`, `bytes_starts_with(a,b)` and `bytes_ends_with(a,b)`
return `bool`. They compare exact bytes including zero and invalid UTF-8.
The empty value is a prefix and suffix of every value. Text arguments
require an explicit conversion. These comparisons are not constant-time.

### `DUR-BYTECOMP-SEARCH`

`bytes_find(a,b)` returns `Option<int>`: the first zero-based byte
offset, `Some(0)` for the empty pattern, or `None` if absent. Overlap
does not change the first-match rule. The search uses time linear in the
two input sizes, with at most four MiB of temporary storage.

### `DUR-BYTECOMP-BUDGET`

The four functions share a per-execution-thread work allowance of
33,554,432 logical bytes. Each call consumes the total lengths of both
inputs, at least one, prior to examining the contents. At the exact limit
the operation completes. A later call with insufficient remaining work
traps before reading the contents. The allowance is separate from text
composition, unchanged blob/arena quotas, and deterministic VM metering.
