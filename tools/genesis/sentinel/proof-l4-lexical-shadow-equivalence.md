# Phase89 adjunct: bounded lexical shadows versus explicit scalar locals

Compare two owned compiler-admitted source modules. In the first,
carry initializes a mutable outer variable from x, enters a lexical
block where a new x is initialized eagerly from the outer x+1, assigns
the inner value to the outer variable, then returns either that value
or the restored outer x. The second version uses a fresh unshadowed
immutable inner binding and an inverted branch. For both, x=MAX traps
on overflow even when the branch would return the outer value.

A second function guard has an eager lexical local shadow initialized
by 1/x, discarded outside the block. The independent reference uses
an explicit unused immutable binding and an inverted branch; both must
trap on x=0 regardless of the selected return branch. Both mains invoke
carry with true and 41.

The actual admitted canonical IR8 differs, with exactly three
matching scalar function names/signatures: carry, guard, main. Two
explicit satisfiable manifest partitions use false and true for
each selected function's Boolean argument with its integer argument
unconstrained. Each main has the explicit nullary domain. Thus the
union covers each selected function's input domain; no callee-domain
assumption is needed. The existing pinned L4 module equivalence
verifier checks all three functions per partition. Six actual
solver-relative UNSAT function outcomes must be VERIFIED, with both
aggregate reports uncertified.

Additionally, run the two original admitted canonical IR modules
through the actual DUR VM at eight signed boundary/ordinary values
for both Boolean choices and both functions (64 observations).
The independent Python oracle checks return values and eager overflow
or division-by-zero traps regardless of branch selection.

This is evidence for these two lowered scalar modules only, not a
general proof of lexical scope or shadow elimination, source lowering,
borrow/alias rules, native machine code, trace/fuel equivalence or
whole-program certification. No new production verifier/profile.
