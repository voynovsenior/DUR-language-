# ADR 0077: float64 in verified ordinary native control flow

Ordinary native emission now admits concrete float64 alongside int and bool
in the bounded scalar-body subset of ADR 0069. It includes local bindings,
assignment, function parameters/results, arithmetic, comparisons, and values
live across short-circuit branches. Arrays and other aggregates, references,
generic signatures and direct builtin calls still require the existing checked
AST backend. An ordinary call can cross that backend boundary if its concrete
scalar signature agrees, including a float64 signature.

The IR has a distinct Float type and exact binary64 constant bits. Its
verifier rejects non-finite constants, mixed arithmetic or comparison
operands, and disagreement at calls, local stores, branch joins and returns.
Runtime arithmetic continues to use the existing checked helpers, including
finite-result checks and traps for both signs of zero divisors. There is no
float-to-int conversion, reassociation, new arithmetic, or added statement,
loop or entry tick. The verifier still charges the same number of units for
each type of structural work; a float64 slot or operand has the same unit
cost as an int slot or operand. Native f64 remains outside consensus.

Explicit deterministic commands keep their int/bool admission and error
policy. The IR verifier also rejects float constants, slots, signatures and
calls in that mode, independently of source admission. No C ABI, freestanding,
VM, or wire format changes. This is not a full native IR or stable attestation.
