# Phase88 adjunct: selected C++ scalar import versus explicit DUR reference

Generate an ordinary, owned C++ source fixture using the previously
admitted single-unit typed scalar import route. The selected choose
function returns (a&b)^(a|b) for true, and a&b otherwise; calc calls it
and XORs the result with the checked constant addition 1+2. The
explicit DUR reference uses the equivalent a^b identity, inverted
branch, and literal mask 3. Both mains select the known result 42.
No C++ binary or external source is executed.

The actual compiler imports the fixture to DUR, then admits both source
modules to distinct canonical IR8. Their three names and signatures
(calc, choose, main) match. Two explicit satisfiable manifest partitions
cover both Boolean values, with both signed integer arguments arbitrary,
and each main has the explicit nullary domain. Existing L4
module-equivalence analysis checks all three functions per partition;
six actual pinned-Z3 solver-relative UNSAT outcomes must be VERIFIED.
Both reports must remain uncertified.

Also compare both original canonical IR modules through the actual DUR
VM on MIN, -1, 0, MAX for both integer arguments and both Boolean values,
for choose and calc (128 observations). The independent Python oracle
uses bitwise selection and mask 3.

The checked addition in the source is constant and in range. This test
does not claim dynamic C++ checked-overflow semantics or generalized
C++ source correctness. Proof is only equivalence of the admitted
lowered IR of these fixtures, not a proof of C++ language semantics,
arbitrary imports, project import/linking, source lowering, native
instruction semantics, fuel/trace equivalence or whole-program
certification. No new production verifier/profile is introduced.
