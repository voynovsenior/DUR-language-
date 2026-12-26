# Phase83 adjunct: exact checked signed left-shift bounds

For a signed 64-bit input and valid count k in 0..63, a checked left shift
fits exactly iff MIN >> k <= a <= MAX >> k (arithmetic right shifts).
This is equivalent both to 128-bit widened exact multiplication by 2^k
being representable in signed 64 bits and to the existing signed shift
roundtrip guard recovering the original operand. The low word matches
the low 64 bits of the widened product even when the operation traps.
At k=63 precisely -1 and 0 fit. Invalid counts are outside this lemma
and remain covered by the existing verifier.

There is one actual QF_BV query per count (64) with pinned Z3; every query
must return UNSAT, not UNKNOWN. This establishes the exact range predicate
useful for future compiler optimizations, not that any new lowering is
already implemented or verified.

A separate native test regenerates canonical IR and LLVM x64 object
exactly from the actual compiler, compares their bytes with the existing
divshift fixtures, and links two existing ordinary arithmetic functions
(divshl and shldiv) into a C driver. 1,384 triples around both exact bounds
for every count, including adjacent representable integers and endpoints,
are compared with independent Python integer multiplication and actual DUR
VM execution. Division by one is neutral in these comparisons. Native
overflow status and unchanged output canary plus VM overflow trap are
checked as well as successful outputs. This adds no machine profile or
whole-program proof, and does not establish physical ARM execution.
