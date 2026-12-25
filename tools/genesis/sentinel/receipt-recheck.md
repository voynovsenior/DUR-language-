# Scoped Sentinel receipt recheck (Phase46)

A standalone independent replay invocation for Phase43 typed reports and Phase45 typed L4 reports. It does not merely validate hash syntax: reruns the original scoped verifiers on explicit caller-provided files and trusted pinned compiler/solver, canonicalizes the resulting report, and compares every field to the purported receipt. No new proof system, signature check, or origin authentication is claimed; repeated check uses the existing independently implemented profile validators. An exact match reproduces only their stated scope.

Inputs are supplied separately on the command line, never read from receipt values: explicit mode (typed or l4), before input, optional after input, compiler path and compiler SHA-256, function, budget, L4/L5 profile selectors, object, solver library and timeout. Pinning identifies the compiler bytes but does not establish their trustworthiness. The machine object and alleged receipt are untrusted data and never executed. No receipt field is used as a path or execution instruction. The inherited scoped report checks operate on copied compiler and data snapshots.

Bounded receipt input 256 KiB; strict UTF-8 JSON, duplicate keys rejected at every depth, non-standard NaN/Infinity and nonfinite numeric overflow refused, unknown profile or claiming certification refused. Exact canonical JSON comparison uses sorted keys and explicit compact ASCII encoding, retaining type distinctions between values such as true, 1, and "1". Receipt raw and canonical hashes plus recomputed canonical hash are recorded, as are requested check statuses and complete recomputed receipt.

Statuses are about replay, not mathematical proof:
* MATCHED: all requested outcomes are determinate and exact canonical receipts match. The matched original outcomes may include FAILED (a genuine counterexample or rejected machine object); inspect requested_statuses.
* MATCHED_INCONCLUSIVE: exact canonical replay of UNKNOWN/UNSUPPORTED requested checks. Not successful verification.
* MISMATCH: recomputed determinate receipt differs; this does not prove malicious tampering. Another valid solver model, differing profile parameters, original artifact bytes, or version could explain a mismatch.
* UNKNOWN: malformed receipt, unavailable trust/solver or inconclusive mismatching recomputation; no unsupported conclusion.

No new authorization or certificate: certified is always false and certificate always null. Exit 0 means matching determinate receipt, 3 mismatch, 2 unknown or inconclusively matched. This never implies whole-program safety, machine correctness beyond selected leaf, source correctness or authenticity. In particular a solver SAT model can vary between legitimate invocations: the strict check may report mismatch even when both receipts describe valid witnesses. Preserve input and tool artifacts for repeatability.

Example:

    python3 tools/genesis/sentinel/sentinel_receipt_recheck.py alleged.json before.durir \
      --mode l4 --after after.durir --compiler /trusted/dur-genesis \
      --compiler-sha256 EXACT_SHA256 --function f \
      --l4-profile terminal-tree --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

Focused tests: strict parsing, explicit mode, exact actual machine receipt with altered fields and modified object, wrong compiler pin and matched inconclusive object request, untrusted executable-form receipt path values never acted upon, exact actual solver UNSAT and VM-confirmed SAT receipts, missing solver and query-hash tampering.

## Explicit conditional L3/L4 report replay

The standalone `sentinel_typed_precondition.py` conditional report
(`dur3-sentinel-conditional-report-v1`) can be independently replayed
using two additional exact recheck modes. The original `typed` and
`l4` modes retain their requested scope and defaults.

L3 contract example:

    python3 tools/genesis/sentinel/sentinel_receipt_recheck.py receipt.json input.dur \
      --mode conditional-contract --spec contract.json --function f \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

L4 conditional equivalence:

    python3 tools/genesis/sentinel/sentinel_receipt_recheck.py receipt.json before.dur \
      --mode conditional-equiv --after after.dur --spec preconditions.json --function f \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

The caller must independently supply original code/wire input paths, mode,
function, exact spec path, trusted compiler path and SHA-256, pinned
solver path, and same timeout if nondefault. Receipt fields are data,
never authority for file paths, executable, arguments, pins, supplied
spec contents or proof profile. The raw spec bytes are read independently,
solver bytes checked against exact pin and copied into a private
temporary snapshot, and actual conditional report regenerated from
explicit inputs. Compiler independently re-admits identical snapshots,
actual Z3 confirms precondition SAT and rechecks the violation query,
and every SAT witness must pass original VM verification again.

Strict JSON parsing, duplicate-key rejection and canonical full-report
comparison apply. A whitespace-only change to the receipt file itself
does not affect canonical report comparison. A whitespace-only change
to the explicit spec file *does* affect exact replay because the
original raw spec hash is part of the proof receipt; the canonical
constraint and query hashes may remain unchanged. This mismatch is not
evidence of malicious tampering. A changed solver model or actual
report also cannot be called an exact match, even if another valid
witness exists.

* MATCHED (exit 0): exact all fields and conclusive result, either
  VERIFIED conditional property or FAILED with independently reproduced
  counterexample. MATCHED does not assert the property holds when the
  replayed outcome is FAILED.
* MISMATCH (exit 3): a conclusive recomputation differs from the
  supplied canonical receipt. No authenticity/tamper attribution.
* MATCHED_INCONCLUSIVE (exit 2): exact replay of admitted but
  unsupported/unknown proof, not successful proof.
* UNKNOWN (exit 2): unavailable/mismatched compiler or solver authority,
  missing explicit inputs, malformed receipt, or inconclusive differing
  recomputation; do not conclude mismatch solely from lack of authority.

Modes reject incompatible L4/L5/Shield-specific parameters. The
conditional rechecker summarizes only the requested L3 or L4 outcome;
it does not add L2, L5, callsite proof, runtime precondition enforcement,
proof certificate, signature verification, authenticity of receipt
origin or broader certification. Both report and recheck explicitly
retain certified=false and certificate=null.
