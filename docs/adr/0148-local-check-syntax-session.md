# ADR 0148 — Local toolchain-free incremental syntax sessions

Status: 2.1.5 development; not a stable conformance claim.
[ADR 0203](0203-exact-check-session-report-cache.md) extends the reuse
implementation described below without changing this wire protocol.

Opt in with `dur-next check-session ENTRY.dur`. Each exact `check` line
(LF or CRLF) requests one check. The response is one flushed JSON line with
schema 1, per-request cache counters, and the unchanged `check-json`
object under `report`. Responses include ordinary compiler rejections;
those do not end the session. EOF ends cleanly. Unknown or oversized
requests and requests beyond 4096 end with a CLI error. No Rust toolchain,
backend, background process, socket, or cache directory is required.

The cache reuses only cloned unlinked parse trees whose padded body is
byte-for-byte identical and whose scoped parse mode matches. Every request
reopens each source and rechecks limits, source encoding, import headers,
module paths and authorization; import linking, visibility, all type and
ownership checks run fresh. Changed bytes are parsed; removed dependencies
are discarded. Different canonical project roots clear the cache. At most
64 files and 1 MiB of source bytes are retained, the same source bounds as
one project. This is a parse cache, not reusable type information, native
object files, or a full incremental compiler.
