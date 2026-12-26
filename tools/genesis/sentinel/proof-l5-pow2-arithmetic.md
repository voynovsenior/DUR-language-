# Phase80 adjunct: signed power-of-two division and remainder

This adds arithmetic lemmas for the existing Phase79 divarith profile;
it does not create a new machine profile, change accepted machine code, or
assert a certificate. In the existing signed 64-bit quotient/remainder
semantics, for every representable nonzero signed divisor of the form
+2^k or -2^k (127 constants), prove that on the nontrapping domain:

* signed quotient is the unsigned magnitude shifted right by k, with the
  quotient sign restored (truncation toward zero);
* signed remainder is the magnitude masked by 2^k-1, with the dividend
  sign restored;
* 65-bit widened dividend equals widened quotient times divisor plus
  widened remainder.

The reference uses 65 bits for magnitude and signs. The single omitted
case, MIN divided by -1, is explicitly outside the nontrapping domain.
Phase79 already checks its trap guard for both quotient and remainder.
The proof checks SMT bit-vector arithmetic, not physical divider hardware.
No assertion is made for other divisors or new instructions.

The actual pinned Linux x64 Z3 library runs 127 independent UNSAT queries
(one per divisor) with a 10-second limit per query. Unknown and timeout
fail the test. A separate native test regenerates the canonical IR and
LLVM x64 object exactly from the actual compiler, compares their bytes
against Phase79 fixtures, then links the object's four arithmetic
functions (divadd, remadd, adddiv, addrem) into an ordinary C test driver.
4,064 input triples are checked against Python integer magnitude
arithmetic and the actual DUR VM, including MIN/-1 overflow and unchanged
native output canary. Addition is zero for this particular comparison.
The Phase79 machine checks and their assumptions remain unchanged. No
ARM64 physical execution, whole-program proof, hardware proof, or new
certified output is claimed.
