# Phase87 adjunct: bounded scalar generic instantiation equivalence

Compare actual compiler-admitted modules with a selected explicit
choose<int> generic instantiation versus an ordinary concrete int
function. The generic selects between its two parameters using a
local immutable binding and Boolean flag. The concrete body uses an
inverted condition and swaps branch positions. Both callers use the
selected value in checked addition by one, and main invokes the caller
with a result of 42.

The actual canonical IR8 differs, but retains exactly the same three
scalar signatures and function names: choose, calc, main. Two explicit
manifest partitions use false and true for the Boolean flag of choose
and calc, with both integer inputs unconstrained. Each main has the
explicit nullary domain. Thus the union covers each selected function's
scalar input domain, without assuming the callee domain at a callsite.
The existing pinned L4 module-equivalence verifier checks six
solver-relative UNSAT function outcomes (three per partition), including
the checked caller arithmetic. Both overall receipts must be VERIFIED
and uncertified.

Additionally, run both original canonical IR modules through the actual
DUR VM at MIN, -1, 0, MAX for both integer arguments and both Boolean
cases for choose and calc (128 observations). Compare to independent
Python integer selection and checked +1, including overflow when MAX
is selected by calc.

This evidence is about the admitted lowered IR of this specific scalar
instantiation, not a proof of general generic erasure or source
lowering, polymorphic recursion, runtime generic dispatch, arbitrary
program equivalence, native machine code, trace/fuel equivalence or
whole-program certification. No production verifier/profile is changed.
