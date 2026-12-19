# ADR 0069: verify scalar bodies in ordinary native builds

Ordinary DUR Next native emission now attempts the shared typed scalar IR
**after** the same type, ownership and effect checks. It is a per-function
choice, not a program-wide profile change. An eligible body uses the bounded
int/bool statement and expression grammar from ADR 0041 and has a concrete
int/bool signature. A call in such a body may target any already checked ordinary
function with a concrete int/bool signature, even if its own body needs the
legacy checked-AST emitter. Generic signatures and direct builtin calls are
not eligible. All source, including unreachable statements, is classified.

Both emitters use the same general-native Rust function symbols; calls cross
the boundary in either direction without wrappers or extra budget ticks.
Each verified CFG preserves the existing left-to-right evaluation, checked
arithmetic, short circuit, function-entry guard and statement/loop ticks.
Both share the existing runtime prelude. No host operation is newly admitted
or authorized by this backend selection. Generated Rust text and its internal
names are not a public ABI.

If a body is outside the subset, use the existing checked AST. If the optional
whole-project verification work budget of ADR 0064 is exhausted, keep the
already verified functions and use checked AST for the current and remaining
functions. A verification inconsistency other than that explicit budget
limit is an error, not a fallback. The selection applies to file/package
build, run and Rust export, and to the library general emitter. Ordinary check
continues to mean frontend validation; it does not run code generation.

Explicit deterministic commands still scan the **whole linked project**, reject
non-scalar/effectful source even if unreachable, and require every body to pass
the complete verifier within its budget. They never use the fallback. The
freestanding and C ABI exports and all bytecode/VM profiles are unchanged.
This is a mixed native backend, not a general typed IR, effect proof,
consensus result, or stable-gate attestation.
