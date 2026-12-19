# ADR 0023: Explicit DUR1 preview for bounded portable control flow

**Status:** accepted for the portable bootstrap slice, not DUR Next or a consensus VM.

DUR0 remains the original straight-line wire. `dur build` still produces exactly DUR0, and
existing DUR0 artifacts remain readable. `dur check-flow FILE.dur` and
`dur build-flow FILE.dur FILE.durb` use the new opt-in source path. The ordinary
`dur verify` and `dur run` commands recognize both versions.

The source is one legacy integer `main` with its ordinary immutable integer locals,
followed by a return or an exhaustive `if (integer_expression) { tail } else { tail }`.
A tail may be a return or another such conditional. Zero is false, any other
integer is true. Both arms are checked; only the selected arm executes. Locals
inside these arms, loops, comparisons, other scalar types, calls, DUR Next modules
and host operations are out of scope. Expression and branch nesting keep an
independent bound below 64.

DUR1 is the bytes `44 55 52 31`, then instructions, then a single `00` sentinel
which is not an instruction. No trailing data is permitted. Every instruction's
zero-based ordinal is its only possible destination register; only value
instructions define that register. All registers contain signed 64-bit integers.
Numbers in the wire are little-endian; register and target operands are unsigned
32-bit ordinals, not byte offsets.

| Opcode, hex | Operands | Semantics |
| --- | --- | --- |
| 01 | i64 literal | Define register |
| 02 | register | Copy |
| 03 | register | Checked negation |
| 2b, 2d, 2a, 2f, 25 | left register, right register | Checked signed add, subtract, multiply, divide, remainder |
| 04 | condition register, target | If condition is zero, jump to target; otherwise go to the following instruction |
| 05 | target | Jump |
| 06 | register | Return value |

A jump can target only a strictly later, existing instruction. Every instruction
must be reachable in the structural graph; both conditional successors are
considered reachable regardless of the runtime value. Reachable paths cannot
fall off the end. At merges, a register is available only if defined on **every**
incoming path. No instruction reads its own or a later ordinal. The decoder
validates the complete wire before the interpreter executes. Arithmetic traps
are execution results, not verifier errors.

Both versions cap the wire at 100,000 bytes and the instruction count at 10,000.
Execution charges one fuel unit per executed instruction (including control
instructions in DUR1); the normal API budgets 10,000, and a caller may set a
stricter budget with `VerifiedProgram::execute_with_fuel`. Forward-only flow
cannot execute an instruction twice. Verification visits the acyclic graph once
in ordinal order and intersects bounded bitsets. No host capabilities, inputs,
clock, mutable shared state, or floating point are accessible to the interpreter.

This is a portable integer control-flow slice, not a finalized DVM, bytecode
compiler for the full language, or specification of consensus gas/public host ABI.

Example (with a built `dur` on PATH):

```sh
dur check-flow examples/portable_flow.dur
dur build-flow examples/portable_flow.dur portable_flow.durb
dur verify portable_flow.durb
dur run portable_flow.durb
```

The example prints `40`; it does not evaluate the division in the untaken arm.
