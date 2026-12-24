# ADR 0234: Genesis IR3 terminal conditionals

IR3 extends the two earlier Genesis canonical interchange profiles. Header
DURIR 3 i64-checked is required iff a new instruction appears. Otherwise
IR1 and IR2 byte and admission behavior remain unchanged.

A function optionally ends with one terminal if/else statement after
its shared immutable locals. The condition must be one comparison of two
signed int64 expressions. Each arm contains one return expression; no nested
conditional, branch-local binding, assignment, loop or short-circuit logical
operator. All expressions reuse the existing checked int64 operations and
acyclic calls. The actual frontend, type/ownership checks and deterministic
scalar CFG verifier remain prerequisites.

Postfix encodes the condition operands left-to-right, then eq/ne/lt/le/gt/ge.
Comparison consumes exactly two int64 operands from an otherwise empty stack
and produces a transient Boolean. Its sole consumer is the next instruction,
brfalse N (absolute zero-based index of first else-arm instruction).
True executes the next instruction. False jumps directly to N. Each arm is
nonempty, consumes only int64 operands, has no binds, and terminates with ret,
which consumes exactly one int64 result and returns. Strict shape requires
one brfalse immediately after the only comparison, target immediately after
the first ret and a second ret as final instruction. Both arms are checked
independently from an empty operand stack against the initialized shared
locals. Source spans cover the condition start through the final else return
expression, not each machine instruction. Trap order is left-to-right and
only the selected arm may run; an untaken overflow does not trap.

Budget and call-depth checks conservatively include both arms and all call
edges, even statically unreachable ones. This is intentionally not general
CFG, arbitrary Boolean computation or full machine verification.
