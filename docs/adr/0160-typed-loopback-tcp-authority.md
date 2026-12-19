# ADR 0160 — Explicit loopback-only exchange authority

Status: 2.1.5 development; not a stable conformance claim.

`tcp_loopback_cap() -> Option<LoopbackTcpCap>` issues an opaque,
thread-bound authority only if the existing host-configured numeric
endpoint is a loopback address. Acquisition does not connect. Missing,
invalid and non-loopback endpoint configuration grants no such token.
Caller code cannot specify a destination address through this API.

`tcp_exchange_with(LoopbackTcpCap, Bytes) -> BytesResult` uses that one
endpoint and the existing length-framed protocol. It shares the legacy
process-wide 64-call budget, deadline, and 1 MiB request/response limits.
Neither the new functions nor the token are admitted to deterministic
native/C ABI profiles; the effects checker rejects them in pure calls.
Existing preview functions retain their original explicit host-configured
behavior for compatibility. This is not arbitrary network capability,
socket access, remote discovery, TLS, or an OS sandbox.
