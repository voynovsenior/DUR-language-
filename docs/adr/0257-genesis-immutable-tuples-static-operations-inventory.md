# ADR 0257 — immutable local tuples, static signed operations, project inventory

Experimental typed IR8 adds explicitly declared root immutable `Tuple<int,bool,...>`
locals (1..8 flat signed i64/Bool fields; constructor literal; projection `.0`–`.7`
of a named initialized local only). Original full type/ownership frontend first;
collect the explicit declarations before inference, rewrite each field to
a fresh deterministic collision-checked scalar immutable binding in written
left-to-right order, replace field projections, run ordinary deterministic
frontend and unchanged IR8 validator. Each field is evaluated exactly once,
including unused fields, preserving first trap order. No tuple ABI/return,
whole-value copying, nesting, mutable bindings, heap allocation, generic+tuple
mixing, arbitrary inferred aggregates or general borrow checker claim. IR8 wire
still comprises scalar slots; recovery reconstructs concrete scalar form,
not the original tuple syntax. Original terminal source span model unchanged.

Typed Go and Rust source importers admit static `/`, `%`, `<<`, `>>` only
with both operands known signed representable i64. Division and remainder
truncate toward zero and use signed remainder; reject zero divisor and
MIN/-1 for both. Require shift count 0..63, exact mathematical signed left
result representable in i64 and signed arithmetic right. Respect Go and
Rust distinct operator precedence, reject dynamic operations and every
intermediate overflow, unchecked wrapping, unsupported syntax/types. Existing
checked IR instructions emitted, not special host arithmetic. Previous
accepted source/wire unchanged. This is limited source-only import, not
execution of arbitrary foreign input.

`dur-genesis typed project inventory DIR` validates one immutable bounded
v2/v3 project snapshot using existing exact lock check, then returns JSON
`genesis-typed-project-inventory-v1`: project/version, manifest_format 2/3,
lock_verified true, exact manifest/IR/lock SHA256 and 1..8 ordered relative
portable source basenames and exact SHA256. For v3 the entry is first and
module names are strictly sorted; v2 one entry. Missing or stale lock,
malformed paths or invalid source returns nonzero and no report. No files
written, no program execution, no digest of unlisted data; no claim of OS
identity or race-proof filesystem sandbox. Studio exposes the same fixed
command via selected typed DPM path, authenticated main-process snapshot,
validated bounded JSON, stale/dirty/foreign profile refusal, no writes.
