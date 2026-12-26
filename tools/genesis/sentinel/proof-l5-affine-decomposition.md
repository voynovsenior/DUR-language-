# Phase86 optional test-only affine theorem decomposition

The existing Phase84 exact rerun produced one solver UNKNOWN at the
unchanged 5000ms query budget for scale 7 followed by subtraction. A
subsequent isolated test passed, and the Phase85 full suite also passed
without modification. The production checker and accepted object
profiles remain unchanged. This test-only patch addresses solve-time
variability without treating UNKNOWN as evidence.

The original universal formula asks whether the strength-reduced low
word differs from the widened product low word, the first overflow flag
differs, the second failure-path predicate differs, or the successful
result differs. Its constants and operations are unchanged: scales
2, 3, 7, 10 followed by checked add/sub. Every original input remains
unconstrained.

For each constant k, prove three universally quantified bit-vector
lemmas by refutation:
1. The selected low-word expression equals the direct 64-bit product
   a*k modulo 2^64.
2. That 64-bit product equals the low word of the widened signed product.
3. The first flag, with the established equal low word substituted,
   equals the widened overflow predicate. The original k=2 sign
   comparison and k!=2 high-word comparison remain exactly those used.

The first two lemmas give low=ref_low by transitivity. Substitution of
equal bit-vectors into the sign/high-word guard makes the third lemma
apply to the original flag, so flag1=ref1. Now prove the original
ordered-outcome disjunction impossible for each add/sub operation using
only these two established equalities. The composition query retains
both original arithmetic definitions, both second-overflow definitions,
and the exact original disjunction; no equality of second flags or
results is assumed. The common intermediate words and Boolean first
flags are universally arbitrary under those proved equalities. This
therefore covers all original (a,b) by instantiation.

The proof checks 14 actual pinned Z3 UNSAT queries (12 scale lemmas and
two composition queries), retaining exactly the previous 5000ms timeout
per query and the strict assertion that every result is UNSAT. SAT,
UNKNOWN, missing or different solver results still fail. No production
certificate semantics, machine admission, or accepted arithmetic is
modified. Existing native/VM tests stay unchanged.

Three same-host alternating runs of the original and decomposed tests,
and the complete seven-test affine module, are retained as observed
timing samples, not cross-machine benchmarks or a guarantee of
future solver performance.
