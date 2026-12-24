# L4 IR8 checked constant proof, opt-in v3

Run `python3 tools/genesis/sentinel/verify_ir_equivalence.py before.durir after.durir f --checked-constants`.
Report profile: `dur3-l4-ir8-checked-constants-v3`. The neutral-only v1/v2
defaults and their proof reports are unchanged. v3 only accepts the already
independently validated, canonical IR8 signed i64 pure expression subset
with one terminal return, matching positional signatures, and no locals,
calls, branches, Boolean data, or cross-profile comparison.

The new rewrites replace a closed subtree only when both child expressions
(or the child of a unary operation) have individually normalized to exact
i64 constants and the checked operation succeeds. Python arbitrary precision
integer arithmetic implements add, sub, mul, neg, bitwise operations,
truncating signed div/rem, mathematical checked left shift, arithmetic right
shift. It explicitly refuses divide/remainder by zero, MIN/-1 for both,
counts outside 0..63, and any result outside signed i64. No floating-point
division, wrapping checked operations, or removal of a potentially trapping
subtree. Nonconstant operations retain order; previous neutral identities
remain available, as proved in proof-l4-neutral-identities.md.

**Argument:** induction on the ordered expression tree. Leaves are exact.
When all children have reduced to literals, each has already been proved
total and equivalent in this semantic scope. Evaluation of the closed
operator is deterministic and its signed range and fault prerequisites
are independently checked; substitution by its exact result cannot alter
the first arithmetic fault of an enclosing expression. Failed checks
retain the original subtree in order. Other operations retain ordered
children (or use the previous total neutral identities). Exact shared
arena structural equality of normalized roots therefore entails identical
return value or first arithmetic trap category for every positional input
under the admitted semantics. This is not a proof of resource/fuel/trace
equivalence, source lowering, ABI, native instructions or whole programs;
the Python checker, its semantic model and the argument are trusted.
Different normal forms remain UNKNOWN, not a disproof.

Controls cover boundary signed arithmetic and remainder signs, nested
constant identities, rejection of fault elimination and fault reordering,
cross-profile refusal, wrong expected constants, and existing conservative
nonconstant restrictions. 828 concrete closed-expression cases run against
the genuine DUR typed VM (including arithmetic faults). The source replay
test compiles both source forms using a pinned trusted local compiler,
compares their exact IR8 and checks refusal of mismatched source. These
are empirical controls, not the proof itself.
