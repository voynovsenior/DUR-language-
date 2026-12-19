# ADR 0005: bounded runtime values and opt-in host capabilities

**Status:** accepted for Build 3 alpha only.

## Runtime model

The compiler adds typed host intrinsics, not arbitrary FFI. Text literals are UTF‑8; the first slice implements escaped newline, carriage return, tab, NUL, quote and backslash. Strings, byte buffers and JSON values are represented by distinct unforgeable-by-language typed arena indices. Values are immutable snapshots. The single-thread-per-process arena caps individual values, live retained handles and approximate accounting. This is not a cache, garbage collector, memory-proof or sandbox. A failure reports a runtime trap and exits; there is no exception recovery yet.

Byte functions use unsigned values exposed as int 0–255 and end-exclusive checked ranges. JSON serialization is provided by serde_json with deliberately limited typed operations. No consensus-canonical representation or protocol signing format is provided. Rejecting invalid forms does not make JSON harmless in every downstream context.

## External capabilities

DUR code cannot itself set endpoint/path permissions. The embedder supplies DUR_STORAGE_ROOT (one controlled absolute directory through the cap-std directory capability) and/or DUR_NET_ADDR (one numeric socket address). File keys are single ASCII components; the API exposes bounded reads and exclusively created files, not unrestricted paths, updates, listing, or deletes. The directory is expected to be dedicated and trusted. No database transaction, concurrent snapshot, crash recovery or quota guarantee is claimed. TCP uses length-prefixed bounded payloads and an elapsed-time deadline; no DNS, peer discovery, TLS, or privilege escalation. External operations are separately limited per program in addition to the native execution meter.

## Cryptographic boundary

SHA-256 and Ed25519 verification call released libraries. ed25519_verify uses strict verification and accepts only public key, message and signature. There is no private-key storage or signing API in this release. The sample verifies a public standard test vector; production identity/key trust is outside scope. The Rust host lockfile is pinned and embedded in the compiler; builds that use host functions are compiled through Cargo in a private temporary directory. Numeric-only programs can still use the existing rustc-only path.

## Next steps

Typed recoverable errors, imports/modules, versioning and audited host interfaces are prerequisites for maintainable multi-package programs. Binary encoding, TLS, persistent transactional state and verified protocol integration require separate design and tests. Model training requires floating-point and tensor/backend work. None of these are implied by this slice.
