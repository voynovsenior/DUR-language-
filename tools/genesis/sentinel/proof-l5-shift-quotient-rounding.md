# Phase82 adjunct: signed arithmetic shift and truncating quotient

This arithmetic theorem is an adjunct to the existing checked shift and
division profiles. It adds no instructions or profile, and does not
replace the compiler or claim to certify whole programs.

For every 64-bit signed dividend a and count k in 0..63, let d=2^k,
floor=arith_shift_right(a,k), and residual=low_k_bits(a). These are
computed in a 65-bit widened signed reference (d at k=63 is not a
representable positive DUR i64 literal). The arithmetic right shift is
floor division, not truncation toward zero. The truncating quotient is
floor + 1 exactly when a is negative and residual is nonzero. Its
remainder is residual - d in that case, residual otherwise. Furthermore
a = floor*d+residual and 0 <= residual < d. This prevents incorrectly
treating an arithmetic shift as signed truncating division for negative
nonmultiples.

The actual pinned Linux x64 Z3 library checks one QF_BV query per count
against independently widened signed division and remainder. All 64
queries must return UNSAT, with a 10-second limit; UNKNOWN fails.
The claim is mathematical arithmetic only; Phase81 machine profile
boundaries and native/VM observations remain independent.
