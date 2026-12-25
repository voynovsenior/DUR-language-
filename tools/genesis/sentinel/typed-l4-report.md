# Scoped unified typed report with optional L4 (Phase45)

The sibling CLI sentinel_typed_l4_report.py extends the Phase43 reporting driver, without changing its code or claim scope. It requires two inputs (.dur or canonical .durir), an explicit trusted compiler executable and exact SHA-256, function, explicit L4 profile and pinned local Z3 library. The adapter copies the compiler once, checks the pin before execution, and uses the same bytes for both typed check/source lowerings and counterexample replay. Both inputs are independently admitted by the actual compiler; canonical IR snapshots are replayed and their hashes must equal recorded admissions. Optional L5 remains the Phase43 machine checker on the BEFORE input/object only. The supplied object is data, never executed. Shield remains a separate static envelope, not memory verification.

Three explicit L4 profiles (existing independent checkers, unchanged):

* terminal-tree: bounded mixed i64/Bool terminal control flow.
* total-local-tree: terminal trees with bounded pure total immutable root locals, under earlier normalization assumptions.
* total-local-linear: branchless sibling with total locals and the bounded constant-guard adapter.

At least one root binding is required in the two local profiles; all earlier arity, tree, operation count, expansion and timeout limits apply. The adapter computes the exact query digest from the admitted profile, then invokes that checker against a copied library whose actual hash equals the existing Z3 pin. For an affirmative or counterexample receipt, the profile, function, both exact original IR hashes, exact query hash, Z3 hash/version and (for counterexamples) original compiler hash must all match. SAT additionally triggers an independent repetition of both exact original VM observations (canonical typed arguments, correct result/trap categories). This is in addition to the prior checker-specific witness replay. A forged receipt with changed identity or outcome fails closed.

L4 status:
* VERIFIED: specifically solver-relative UNSAT for supported inputs under the chosen encoder/normalization and pinned Z3. Not a general proof certificate.
* FAILED with counterexample-replayed-on-pinned-original-VM: real checked SAT model and different original VM observations.
* FAILED with after-input-admission-rejected: trusted compiler rejected the second input; no claim that two executable programs differ. This is separate from SAT.
* UNKNOWN: missing/invalid authority, missing solver, bad pin/timeout, malformed/forged receipt, unavailable tool, or inconclusive analysis.
* UNSUPPORTED: no known profile selected or admitted programs outside its scope.

L2 and L3 remain UNSUPPORTED; certificate always null, certified always false. L1, static Shield, L4 and optional L5 may differ in status. E.g. Shield budget rejection does not mean functional L4 failure (fuel is out of L4 scope); modified machine object may fail L5 while IR equivalence remains valid. No whole-program, linked machine, source transformation correctness, memory or fuel/trace equivalence is implied. Exit 0 means only requested scopes passed; 3 at least one requested check FAILED; 2 inconclusive or unsupported.

Example (provide an actually trusted tool and value, not arbitrary binaries):

    python3 tools/genesis/sentinel/sentinel_typed_l4_report.py before.dur after.dur \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --function f --l4-profile terminal-tree \
      --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

Focused tests use actual compiler/solver for three UNSAT and three SAT profile pairs, source and canonical IR replay, additional independent original VM verification, negative receipt identity/outcome, compiler/solver pin mismatch with no execution/loading, invalid after admission, unsupported profile/IR, bad timeout and budget distinction. When actual LLVM19 is provided, simultaneous real L4/L5 success and corrupted-object failure with unchanged L4 are also checked.
