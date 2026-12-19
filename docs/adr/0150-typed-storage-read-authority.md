# ADR 0150 — Typed read-only storage authority

Status: 2.1.5 development; not a stable conformance claim.

`storage_read_cap() -> Option<StorageReadCap>` acquires an opaque,
thread-bound read authority only for the directory configured by the host.
It returns `None` if no usable configuration was supplied. The compiler
does not allow construction from a literal, number, serialized Bytes,
or arbitrary Rust type.

`storage_read_with(StorageReadCap, string) -> BytesResult` reads one
allowed key within the directory to which the token is bound. It uses
the existing checked directory handle, key rules, regular-file checks,
1 MiB per-read limit and the same process-wide storage call budget.
Possessing the token does not allow creation or alteration of any file.
The existing untyped preview storage functions remain source-compatible;
new code should prefer explicit read authority.

Acquisition and reads are marked as external operations. A `pure`
function cannot access either directly or transitively. Deterministic
native, VM and C ABI profiles do not admit this type or these functions.
This development capability is not a general permission hierarchy,
runtime cap revocation or a proof of OS-wide process isolation.
