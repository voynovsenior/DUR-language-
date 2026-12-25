# CIB10 (CIBA/CIAA): metered structured while

A new native DUR-written compiler and independently validated VM fragment
extends CIB9 with one root while loop. The CIBA/CIAA four-byte wire magic
is distinct (A is hexadecimal ten). Earlier CIB1–9 source and wire untouched.

    pure int main(int n) {
        mut int i = 0;
        mut int x = 0;
        while (i < n) {
            x = x + i;
            i = i + 1;
        }
        return x;
    }

The condition is a checked scalar Bool expression. A loop body contains
1..8 explicit assignments to previously initialized mutable scalar locals;
no declarations, nested loops, calls, break/continue, branch-local mutation
or early return. The existing typed terminal if/else may follow the loop.
Checked arithmetic and scalar local typing retain CIB9 rules, including
signed divide/remainder, overflow and zero divisor.

CIBA preserves CIB9 op layouts and adds three no-immediate opcodes:
28 LOOP_HEAD, 29 LOOP_COND, 30 LOOP_END. One well-formed sequential marker
triple allowed before any terminal branch, no nested or repeated loop.
Decoder verifies complete code before invocation; condition stack exactly
one Bool, cleared at LOOP_COND; body stores exact type and writable slot,
1..8 stores, empty stack at LOOP_END. No store in condition, bind or
parameter creation, branch marker or return within condition/body.
A false condition skips the entire body and end marker; LOOP_END jumps to
LOOP_HEAD. Each dispatched instruction, including marker and return, costs
one unit. Fixed budget 512 units; if no return or arithmetic trap in those
512, report TRAP fuel PC (the next unexecuted instruction, zero-based).
A return as instruction 512 succeeds; a return requiring instruction 513
does not execute. Code and input are read-only and scoped to the granted
storage root, program.ciba, args.ciaa, source.dur.

The bounded source, token, stack, slot and instruction limits carry over
from CIB9. This is a genuine metered execution subset in DUR, not an
unmetered looping IR8 backend or general bootstrap compiler. Independent
Python parser/checked bigint interpreter tests exact wire, first trap and
fuel PC. A standalone ordinary DUR native sum(10) reference also returns
45; this is one direct legacy comparison, not equivalence to general
native loops or the Genesis typed VM (which does not implement this
general while feature).
