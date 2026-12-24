# ADR 0250 — explicit IR8 local project profile

DURPROJECT 1 and DURLOCK 1 remain the legacy checked-integer project
protocol. Introduce a separate typed manifest and lock, admitted only via
`dur-genesis typed new DIR` and `dur-genesis typed project lock|check|build|run|test DIR`
(or the corresponding `dur typed` aliases). Rejection never falls back to
the older profile. The canonical manifest has LF endings, final LF and the
following exact fields in this order:

```
DURPROJECT 2
name sample
version 0.1.0
profile typed
entry main.dur
```

DURLOCK 2 binds exact manifest/source bytes and canonical typed IR bytes
by SHA-256. The fixed build destination is project.durir. No command
overwrites an existing lock, project or artifact; no dependency install,
native code execution, internet, or project-wide import. Same local
filesystem assumptions and bounds as ADR 0243. A lock establishes
consistency, not author identity or safety against concurrent filesystem
mutation. A typed project has nullary i64 main like the typed profile.
Tests are 1–32 nullary i64 test_ functions, zero pass, nonzero or trap
fail, each with independent 65536 fuel; Bool test returns are rejected
rather than treated as integers. Complete deterministic report for test
failure and nonzero CLI exit. Separate typed project test profile.
No promise of a package registry or OS confinement.
