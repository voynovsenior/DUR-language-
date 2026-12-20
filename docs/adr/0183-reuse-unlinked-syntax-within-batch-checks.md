# ADR 0183: reuse syntax within a bounded diagnostic batch

`check-batch-json` can reuse the existing in-memory, byte-validated cache of
unlinked syntax within one invocation. Every requested entry still reloads
its own project and import policy, resolves its dependency graph, and runs
the frontend checks in argument order. Syntax reuse never reuses a linked
program, bypasses visibility, suppresses failed entries, or persists on disk.
The existing per-root file and source-byte bounds, input count limit and
version-1 response stay unchanged. A change of directory invalidates the
cache; a later return to an earlier directory is a fresh syntax check.
