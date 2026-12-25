# Conditional mixed-scalar acyclic calls (Phase62)

The existing conditional report now additionally admits selected non-main pure
canonical IR8 function call trees. The no-call profile, query construction, status
vocabulary and existing complete receipt replay remain unchanged. Reports using
the extension disclose the syntactic expansion counts for each side.

Admission: at most eight non-main functions plus exactly trivial main, each at most
four i64/Bool parameters, 128 operations, and eight terminal branch levels; every
non-main function must be reachable from the selected entry across all branches.
Call targets use canonical sorted module indices and must not target main. Each
function's typed operand stack and both terminal branch arms are independently
checked. Reject cycles, more than eight simultaneous call frames, and more than
1024 syntactically expanded operations (including both arms and repeated calls).
The pre-existing worker input, SMT length, time and memory limits also apply.
No locals, mutation, loops, recursive or indirect calls, FFI, memory, or effects
are admitted.

The encoder builds fresh SSA-like value/trap terms at each call instance. Arguments
are evaluated left to right before entering the callee, even if a parameter is
unused or used multiple times; a parameter reference is its already computed
value, not a second invocation. Each call result's error is the first non-OK
argument error, then the callee's first error. Binary operators similarly place
left before right before own trap. A conditional carries its condition error first
and only the chosen arm's value/error. Both branches are encoded to check syntax
and bound cost, but unchosen errors cannot escape. Concrete interpretation
independently executes only the selected branch and exits immediately on the first
trap. Counterexample models must satisfy the explicit precondition and replay
against the original pinned canonical DUR VM, not an inlined intermediate.

As before, a satisfiable precondition is checked separately from the violation
query; actual pinned Z3 UNSAT is solver-relative, not a proof certificate. The
relation observes returned scalar or first arithmetic trap category, not fuel,
trace, call stack, exact trap location, or other resource behavior. No general
machine proof or certification. Contracts hold only for the selected function
and the provided preconditions, not callers.

Tests exercise nested checked calls, nullary helpers, mixed Bool/i64 signatures,
argument ordering, unused but eagerly evaluated arguments, inactive branch trap,
VM-confirmed overflow versus division-by-zero and return mutants, malformed
unreachable/dead-arm/cyclic targets and expansion/depth limits. An independent
10-vector boundary oracle compares concrete interpreter and original VM.
