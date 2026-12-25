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
