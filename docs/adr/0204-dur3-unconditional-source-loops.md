# ADR 0204: unconditional loop blocks in DUR3 source

The explicit transaction source accepts `loop { statements }`. The word
`loop` remains reserved as before. The older portable build commands do not
acquire this syntax.

The body runs without an implicit condition. `continue` jumps to the first
instruction of the innermost loop body; a body that falls through uses the
same unconditional back edge. `break` jumps to the next statement after
the innermost loop. A loop with no reachable source break has no
fallthrough; unreachable statements after it are rejected. A conditional
break is considered conservatively without constant-folding its test.

No opcode, state schema or fuel tariff changes. Back edges, break and
continue use existing jump instructions, each consuming one fuel unit.
An empty loop is one charged jump to itself. An unending loop rolls back
when fuel expires, including any earlier writes in the invocation. Old
`while` source compiles to the same bytecode as before.
