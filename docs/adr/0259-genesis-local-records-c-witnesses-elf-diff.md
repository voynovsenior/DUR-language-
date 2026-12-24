# ADR 0259 — local records, C witnesses, x64 ELF leaves and Studio diff

Experimental development. In ordinary typed source, explicit immutable
local non-generic struct literals can contain 1..8 scalar int/Bool fields
and a module may have at most 32 used record declarations. The original
type/ownership frontend validates before scalar flattening. Fields are
evaluated exactly once in written literal order (not declaration order),
including unused fields, and named field projections map to fresh
collision-checked immutable bindings. Original concrete validation and
unchanged IR8 wire apply. No aggregate ABI, mutation, whole-value copies,
heap, references, nested aggregates, mixed record/tuple/generic modules,
unused unsupported declarations or DPM3 function-unit extension.

C source-only import carries known static signed i64 witnesses through
explicit `const int64_t` bindings, preserving local references and all
executed operations. Division and remainder exclude zero and MIN/-1;
shift counts 0..63, nonnegative left operand and representable exact
results only (negative right shift is implementation-defined in C11,
negative left shift is undefined). No dynamic checked-vs-C-overflow
mismatch or implicit-width translation. Reject unsupported forms before
emitting canonical source.

Sentinel adds a distinct independent narrow typed i64 x86-64 ELF64 System V
leaf profile. Check actual complete symbol interval with exact machine
templates, strict section/linkage/size bounds, no text relocations; unwind
semantics, padding and other symbol bytes, source frontend, linked code,
Windows ABI and whole programs remain outside proof. Actual LLVM19 output
regeneration, machine mutations, truncated input, and native ABI/result
controls. No full machine verification or certified build claim.

Studio compares one SHA-bound previously verified file snapshot against
current open editor content with a bounded exact line-level LCS; keep LF,
CRLF, CR and EOF distinctions, max512 lines and 64KiB each. Clear stale
diff at editor selection/content changes or inventory invalidation. No new
file/IPC access, no writes, no automatic edits, not live verification.
