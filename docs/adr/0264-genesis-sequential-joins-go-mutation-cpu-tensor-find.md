# ADR 0264: bounded sequential joins, checked Go mutation and CPU tensor slice

Status: experimental Genesis IR8, not stable.

## Sequential scalar joins

An ordinary scalar function may now contain two or three linear root
conditional joins. Each selected arm writes previously initialized explicit
mutable scalar locals, then calls the generated continuation with the
selected values. The continuation normalizes the remaining root joins in
order. The complete module permits at most eight expanded join nodes and
128 functions (including generated helpers), preserving existing capture
and per-function resource guards. The branch condition is evaluated once;
only its selected arm and continuation execute. Checked operations and first
fault order remain observable. General joins, nested branch mutation,
loop/branch combinations, early arm returns, new aggregate/parameter
mutation or unbounded CFG support remain refused. Prior single-join wire
bytes are unchanged. This does not add a new wire format or native ABI.

## Source-only Go mutable scalar local witnesses

Admit root explicit initialized `var x int64 = ...` or `var x bool = ...`
with supported linear plain/compound assignments. Statically exact known
integer witnesses are required for potentially checked arithmetic; a dynamic
write invalidates the witness and a later exact assignment can reestablish
it. Total dynamic bitwise operations are permitted; Go `&^=` means bit
clear, normalized to AND with complement. Assignment order remains explicit.
No inferred/short declarations, references, mutable parameters, branch or
loop writes, potentially wrapping dynamic Go arithmetic or broad project
conversion. Preserve legacy source and wire bytes for previously admitted
immutable inputs. Compare original trusted Go programs against imported
DUR source, canonical IR and recovery; finite tests do not establish
universal semantic equivalence.

## Independent formal/profile extension

The new L4 total-local terminal-tree profile first validates the bounded
root immutable local prefix and evaluates only a proved-total subset of
initializers; it normalizes to previously admitted typed scalar terminal
expressions, with conservative bounds. Reject any potentially trapping
initializer rather than erasing/reordering a trap. The QF_BV query checks
return/trap outcomes relative to the pinned solver; SAT counterexample is
checked in the original VM. Independent actual original/normalized VM
comparisons supplement, not replace, the formal scope. No certificate,
trace/fuel equivalence or arbitrary machine validation. See
[scope](../../tools/genesis/sentinel/proof-l4-ir8-total-locals-tree.md).

## Genuine DUR CPU tensor example and Studio Find

An independently written DUR Next module computes bounded checked i64 vector
sum/dot and rank-two matrix multiplication. Explicit shape bounds, exact
checked intermediate arithmetic, rejection on overflow or invalid input.
No CPU SIMD, floating point, GPU, ONNX, training or general tensor library
claim. See [CPU tensor contract](../GENESIS-INT-TENSOR.md).

Studio Find searches the exact active editor buffer by a bounded literal,
case-sensitive nonoverlapping search, with Next/Previous, wrap and accurate
UTF-16 selection. Edits and document changes invalidate old matches.
No filesystem, compiler invocation, network or semantic symbol inference.
The packaged application smoke runs the real Find path after existing
compiler and diagnostics checks. Native platform acceptance remains CI.
