# ADR 0233: Genesis IR2 immutable straight-line bindings and acyclic calls

IR2 extends the opt-in ADR 0231 interchange only. IR1 remains byte-for-byte
canonical for all previously admitted inputs; any IR2-only opcode requires
the header DURIR 2 i64-checked. A module with exclusively IR1 instructions
must use version 1. Readers reject noncanonical mixed versions.

Functions and ranges retain their IR1 representation. A binding instruction
bind N pops the sole operand at a statement boundary, initializes local slot N
exactly once (slots start at zero and proceed without holes), and leaves the
stack empty. local N pushes an initialized local. Locals are signed i64,
per activation; source spelling is not retained. call N refers to the
zero-based index in ascending function-name order. Pop the callee's exact
arity, preserving argument evaluation order from left to right, and push
its signed i64 result. The first trap aborts the caller; no subsequent
arguments, statements or operations execute. Calls to main, unknown names,
builtins and cyclic call graphs, including cycles in unused helpers, reject.

Source admission reuses the actual DUR Next checked AST and deterministic
scalar CFG verifier. A body may now contain zero or more immutable int
bindings before its final return. No mutation, nested blocks, branches,
effects, recursion, other types or arbitrary library calls are admitted.
A canonical stack program may represent the supported operations without
matching any one source spelling; source spans still cover final return
expressions only.

Every function is bounded by the previous 4096 local opcode limit, a maximum
expanded cost of 65536 operations (each call adds its callee's cost plus
the call instruction itself) and depth 32 calls inclusive of the root.
Verification memoizes the cost and depth on the acyclic graph. All previous
module limits remain enforced. This is not a proof of full semantics, timing,
source regeneration or backend equivalence; the machine verifier can retain
its narrower IR1 leaf profile and explicitly decline IR2.
