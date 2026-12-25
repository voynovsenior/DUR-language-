# Sequential literal loops with scalar joins (experimental)
IR8 now accepts multiple root literal ranges and nonterminal scalar joins
in source order, including both for-if-for and if-for-if programs.
The existing admission bounds remain: no nested loop bodies or aliasing
writes, explicit scalar bindings, at most eight original loop sites per
module, 32 iterations per site, 16 writes per body. Empty loops are checked
for unsupported constructs and recursive call edges before erasure.

The whole original AST is type/ownership checked before unrolling.
Every loop becomes ordered scalar statements with the same generated
induction names as the prior single-loop profile. The existing conditional
continuation pass then expands selected branch helpers. Both passes are
bounded: the join limits on prefixes, captures, sequence/decision depth,
and generated functions continue to apply to the expanded program. Final
IR validation retains logical-slot and instruction/fuel bounds. This is
not general runtime looping or native reverse execution.

Tests cover exact-once calls, a lazy condition with a potentially trapping
callee, selected-arm continuation, first trap before or after a join,
zero/decreasing loops, dead recursion, nested constructs and budget limits.
The independent CLI harness compares a signed-bitwise source, wire,
recovered source and selected native C/Rust/Go/Python results against
a deterministic external oracle, and checks prior supported example wire
bytes. Ordinary finite tests do not establish mathematical proof.
