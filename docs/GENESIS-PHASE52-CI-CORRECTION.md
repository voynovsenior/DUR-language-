# Phase52 historical C CI correction

The original Phase52 dedicated workflow run 51770301607, job 160045808916,
failed in the historical C compatibility harness: it attempted to import the
newly admitted mixed range fixture with Phase51, whose exact expected refusal
is "DUR Genesis: typed C admits one range per function". No compiler source
or binary behavior is altered here. The correction pins the exact original
Phase52 parent and Phase51 grandparent as historical reference, and explicitly
requires that precise refusal only for the newly admitted fixture. The candidate
must execute the new mixed fixture through source, wire, recovered VM, and
native C11 O0/O2 UBSan for 65 exact independent checks. All other historical
examples still require exact source/wire. On newer references, the explicit
support flag instead requires exact source/wire for the mixed fixture itself.

Fresh local qualification on exact Phase52 and Phase51 compilers passed
1,017 + 1,017 observations (720 intended mutant differences), eight negatives,
two prior range-pair exact wires, six prior example exact wires, and all 65
new mixed case observations, zero unexpected. The CI-only branch qualifies
the original compiler source with a corrected historical comparison. It is
not merged or force-pushed onto the primary Genesis branch. See
[evidence](evidence/phase52/c52-historical-ci-correction.json).
