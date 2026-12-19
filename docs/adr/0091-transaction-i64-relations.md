# ADR 0091: checked signed comparisons in DUR3 conditions

In the explicit `dur check-transaction` and `dur build-transaction`
source profile, the condition of an `if` or `while` may be either the
existing integer expression (zero is false) or exactly one comparison
of two signed `int64` expressions: `==`, `!=`, `<`, `<=`, `>`, `>=`.
Arithmetic binds tighter than any comparator. Parentheses continue to
group arithmetic operands. Comparisons are not values, so they cannot
be assigned, returned, chained, or nested inside other expressions.
The old portable lexer/parser modes still reject these comparators.

Evaluation is left operand, then right operand, then branch, in that
order. A checked arithmetic trap while evaluating either operand traps
the transaction. The comparison itself cannot overflow at any i64
boundary. All prior staged writes are discarded on either arithmetic
or fuel traps. Integer slot layout and arity do not change; there are no
temporary slots or new executable opcodes.

Lowering compares truncated quotients by two first, then signed residues
if those quotients agree. Quotient differences lie in
`[-9223372036854775807, 9223372036854775807]`; residue differences lie in
`[-2, 2]`. For ordering, a nonzero difference has the same sign as the
original comparison. To test its sign using existing opcodes, add one
if it is even and add zero if it is odd. This never overflows (i64::MAX
is odd), and turns zero into positive one. Its signed remainder modulo
two is then minus one exactly when the original difference is negative.
Operand swaps for reversed comparisons happen only after both expressions
have been evaluated in their original order.

Every emitted operation and branch still costs one unit under DUR3's
existing tariff. Comparison fuel depends on the quotient and residue
paths. No source-level constant fuel is promised. A program with only
old condition syntax emits the same DUR3 bytes; new output uses only
already-valid instructions. Do not equate compatible bytecode execution
with proof of consensus or a stable release.
