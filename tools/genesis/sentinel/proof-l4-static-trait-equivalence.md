# Phase85 adjunct: bounded scalar static-trait call equivalence

Compare two actual admitted DUR modules that implement the same selected
static traits Math (int) and Flag (bool), with a shared method name calc.
The first Flag specialization calls Math with (y,1) or (y,0); the second
calls Math with (1,y) for true and returns y directly for false.
Math uses checked integer addition in both modules, and both main
functions invoke Flag(true,41). Both modules retain precisely the same
three scalar IR8 function names and signatures after actual lowering.

Use the existing pinned module-equivalence verifier, not a new proof
profile. Two manifests cover the disjoint signed first-argument ranges
[MIN,-1] and [0,MAX] for Math, and the two Boolean cases for Flag.
The other arguments are unconstrained. Each main has the explicit
nullary domain. Thus the union covers each selected function's scalar
input domain; no callee-domain assumption is made at a callsite.
The actual canonical IR differs between the two variants. Six function
checks require satisfiable assumptions and solver-relative UNSAT
equivalence of returned scalar or first arithmetic trap category. All six
must be VERIFIED and both aggregate reports remain uncertified.

Additionally, run the two original canonical IR modules through the
pinned DUR VM on fourteen Boolean/integer combinations apiece (twenty-
eight executions total) compared with independent Python integer
arithmetic. Includes signed endpoints and overflow when true with MAX.

This validates selected *lowered* modules only. It is not a general
trait-erasure/source-correctness theorem, optimizer implementation,
proof of dynamic dispatch, arbitrary program equivalence, proof of
native machine instructions or fuel/trace equivalence, or certificate.
