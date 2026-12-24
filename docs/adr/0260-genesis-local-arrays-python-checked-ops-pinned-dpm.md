# ADR 0260 — fixed local arrays, Python checked witnesses, pinned DPM

Experimental profile. Explicit immutable local flat fixed arrays
`int[N]` and `bool[N]` (1..64 elements) may be initialized by exact
literal and read through a named root constant literal index in bounds.
The original type/ownership frontend validates before scalar flattening;
every element evaluates exactly once in written order including unused
elements, and all generated names are collision-checked. Ordinary concrete
checking and unchanged scalar IR8 validator apply. No dynamic/computed
indexes, aggregate return/ABI, mutation, whole-array copy, heap, references,
nested arrays, mixed arrays/record/tuple/generic modules, or new wire format.

Typed source-only Python import accepts known explicit immutable annotated
i64 local witnesses in addition to literals; all admitted intermediate
operations must be representable. Python floor division/remainder only
when checked truncation agrees (same sign or exact integer quotient);
zero and MIN/-1 refusals remain. Shift count0..63 and exact checked left
representability; signed right arithmetic shift. Never execute foreign code
to establish witness, fold or remove operations, assume function results,
or accept dynamic arithmetic/wrapping.

Typed DPM verify/run-verified requires independently supplied exact
canonical lock SHA-256 and budget 1..65536. Re-admit source snapshot and
compare existing canonical project.durir byte-for-byte; compute bounded
Shield envelope. Verify never runs code; separately requested run-verified
executes only the already admitted immutable in-memory module under budget.
No dependency execution/network, no OS isolation, trust only in external
pin, not a signature. Filesystem concurrent mutation/ancestor aliases beyond
the documented local model remain outside guarantees.

Two distinct Sentinel L5 exact checked typed i64 ARM64 Mach-O and x86-64
ELF System V profiles inspect direct multiply/divide/remainder/shift leaves.
Exact native instruction sequences, object layout and selected symbol ranges
only. Not all IR8, arbitrary machine code, source correctness, linking,
native Mac execution or certified whole-program build.

Studio first-lock creation is explicit typed-project operation with native
confirmation cancel default, canonical selected root/identity/dirty/epoch
guards, existing files and symlinks refused, fixed actual compiler call and
post-creation inventory check; no overwrite, auto-retry, implicit build/run
or rollback deletion. Concurrent independent filesystem changes cannot be
made fully atomic by the application; uncertain outcomes remain visible.
