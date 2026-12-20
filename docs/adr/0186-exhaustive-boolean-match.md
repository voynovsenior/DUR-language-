# ADR 0186: exhaustive Boolean matches

A `match` whose first explicit label is `true` or `false` matches a bool
value. It has exactly two arms. The second arm names the other literal or
uses final `_`; repeated labels, typed variant labels, missing cases and
unreachable extra arms are rejected. There are no payload bindings, guards,
implicit conversions or fallthrough. A wildcard alone continues to use the
existing nominal/standard sum match form.

The scrutinee is checked as a bool and evaluated once. Only the matching
body is evaluated, with an ordinary lexical scope for each arm. The compiler
lowers this form to the same checked branch as an `if`, including verification
and execution fuel. This adds no special runtime, or new operand types to
a deterministic or C ABI profile.
