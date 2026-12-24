# ADR 0263: bounded literal ranges, source mutation witnesses, and opt-in diagnostics

Status: accepted for the experimental Genesis IR8 profile; not stable.

## Bounded range normalization

The checked source frontend remains the authority for types and ownership.
Only its canonical `for (int i in start..end)` lowering is admitted. Signed
literal bounds (including negative literals and exact `i64::MIN`) specify a
half-open ascending range; use a wider signed integer to compute the
nonnegative count. A count of zero contributes no runtime operations. The
module permits at most eight loop sites, at most one root range per ordinary
scalar function, sixteen assignment statements in the body and 32
iterations. The original source is checked even when the range is empty;
unsupported constructs are refused instead of being erased. Calls in an
empty body are refused, so an erased call cannot hide a recursion edge.

The induction variable is immutable and hygienically replaced by an explicit
signed literal for each iteration. A generated-name collision is a diagnostic.
Plain/compound writes to previously initialized mutable scalar roots remain
in execution order. No nested range, break, continue, dynamic/computed bound,
mutation of aggregate elements or parameters, or independent effectful loop
is implemented by this profile. Ordinary scalar lowering rechecks the
result. The range is represented by an unrolled sequence in existing IR8,
with its established operation/fuel accounting, checked arithmetic and
ordered traps; this does not add a runtime loop instruction. Negative
induction literals use the same canonical operations as normal source
(including the special MIN literal). Metadata recovery reconstructs the
unrolled scalar representation, not the original spelling of a loop.
Existing programs retain their prior wire bytes.

## Source-only Rust mutable scalars

Explicit initialized `let mut` roots of `i64`/`bool` may use supported
linear writes. Plain assignments and checked compound integer operations
retain each operation and assignment in order; integer arithmetic needing
an overflow/invalid-operation assumption requires an exact local value
witness. A dynamic write clears the witness. Dynamic total bitwise
operations are admitted without an arithmetic witness. No inferred type,
uninitialized mutable local, mutable parameter, reference, branch/loop
mutation or combined array mutation is silently translated. Refusal is
preferred to a different overflow mode or undefined foreign operation.
This is a restricted source import path, not a Rust project transpiler.

## Formal and tooling boundaries

The new independent L4 scalar terminal-tree profile consumes canonical
pure IR8 i64/Bool expressions and disjoint terminal branches, at most four
arguments, 128 operations, eight branch levels. It checks return/trap
behavior with a pinned solver relative to exact QF_BV semantics; a SAT
model is replayed with an independent integer evaluator and exact trusted
VM snapshot. No locals, calls, loops, mutation, whole-program properties,
proof certificates or native machine equivalence are implied. UNKNOWN
is mandatory when the input, trust pin or result cannot be established.
See [proof scope](../../tools/genesis/sentinel/proof-l4-ir8-scalar-terminal-tree-qfbv-z3.md).

Studio offers an opt-in, debounced typed `check` on an exact active source
snapshot. The diagnostic byte location is converted only if it lies on a
valid UTF-8 scalar boundary, and only as a point, never a fictional range.
Compiler refusal without a position remains unpositioned. Edits/switches,
closing the document and closing the panel invalidate old responses.
This is a real check, not execution or a full language server.

The first separately implemented self-hosting milestone is a native
bounded ASCII lexer written in DUR Next with a Rust bootstrap compiler.
See [scanner contract](../GENESIS-SELFHOST-LEXER.md). It is not a self-hosted
compiler, parser or Unicode lexer.
