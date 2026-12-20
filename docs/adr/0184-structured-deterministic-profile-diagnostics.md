# ADR 0184: structured diagnosed admission to the deterministic profile

`dur-next check-deterministic-json ENTRY.dur` and the corresponding package
command check the same program as the existing human-readable deterministic
check. They do not execute or invoke a compiler toolchain. Package, loading,
type, and ownership diagnostics retain their existing code and stage. A
failure specific to the deterministic subset or the verified control-flow
admission uses `DUR-E-PROFILE` and stage `profile`. The top-level version-1
shape and pass/fail process exit convention match `check-json`. This is a
profile admission diagnostic, not a change to the profile or its semantics.
