# CIB7: two-stage acyclic typed helper composition
Separate bounded source format: a pure typed main with <=4 immutable
parameters and a terminal expression `right(left(args))` or
`left(right(args))`. The two independent helper files are pure CIB5 entries.
The selected inner helper takes a mapped list of caller parameters (allowing
reordering/duplication), and the outer helper must accept exactly one
parameter matching the inner helper return type. Its result type must match
the caller declaration. Both helpers and every argument are validated before
execution. CIB7/CIA7 retain CIB6 layout but distinct magic and order semantics:
target 0 means left first, target 1 means right first. The first helper's
actual typed i64/Bool result is forwarded canonically to the second, without
text conversion. A first-stage trap blocks all second-stage computation;
terminal diagnostics prefix FIRST or SECOND to the precise callee-local
trap instruction index. No arbitrary nested expressions or recursive call
graph are supported, and no older CIB version changes.
