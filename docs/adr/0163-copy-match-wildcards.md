# ADR 0163 — Wildcards in checked Copy patterns

Status: 2.1.5 development; not a stable conformance claim.

Add a nonbinding wildcard to constructor payload patterns. Multiple
payload wildcards may occur in one constructor; they consume positions in
the arity check but never introduce a local binding. Add a final whole-arm
wildcard for Copy tagged values. It covers otherwise unmatched variants;
only one is permitted, and it is an error after all variants were already
covered. Matching still evaluates the scrutinee exactly once.

Explicit named patterns retain existing exhaustiveness and duplicate
checks. A wildcard cannot discard an affine owner or affine payload:
use a named pattern and explicit ownership/drop handling instead.
Checked scalar IR can discard a single unused Copy sum payload via a
private verified slot. Whole-arm wildcards currently lower through the
ordinary checked AST path. This is not a general pattern matrix, a new
implicit resource-destruction rule, or deterministic VM admission.
