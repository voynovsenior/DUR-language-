# Complete module equivalence receipt replay (Phase69)

The independent receipt checker now accepts explicit `module-equiv` mode.
The caller supplies both original inputs (source or canonical IR), exact
domain manifest, compiler path and SHA-256 pin, solver library and timeout.
Receipt contents are data only; no paths, pins, options, domain, or second
input are recovered from the alleged report. Legacy/function-specific
arguments and missing either input are refused.

```sh
python3 tools/genesis/sentinel/sentinel_receipt_recheck.py receipt.json before.durir \
  --mode module-equiv --after after.durir --manifest domains.json \
  --compiler /path/to/dur-genesis --compiler-sha256 <explicit-pin> \
  --z3-library /path/to/pinned/libz3.so.4
```

The checker recomputes the complete bounded module-equivalence report on
the explicit pair of inputs and compares all canonical fields. Both
original admissions and the compiler pin must be verified. Recomputed
inventory, row order, per-status counts, total/not_run and aggregate status
are checked for consistency, as in module-contract replay. For L4 rows,
the checker validates the actual solver identity and SAT precondition,
query/domain digest format, recalculates the canonical domain hash and
constructive nonvacuity witness from the declared scalar signature, and
checks the counterexample model independently against that domain. FAILED
requires the exact pinned original VM identity, the dual-VM evidence kind,
distinct before/after outcomes and both valid scalar or arithmetic trap
outcome encodings. The actual module equivalence recomputation invokes both
original canonical VMs on checked SAT models.

Status semantics are the same conservative complete-coverage rules as
module contract replay:

- MATCHED (0): complete conclusive coverage and exact reproduced report.
- MISMATCH (3): complete conclusive recomputation differs. Changed inputs
  or domain manifest can legitimately differ; no attribution of tampering.
- MATCHED_INCONCLUSIVE (2): exact but incomplete, unsupported or unknown
  coverage; even if some functions have checked counterexamples.
- UNKNOWN (2): incomplete recomputation differs, authority/admission missing,
  malformed report, invalid coverage, domain/model/outcome, or inability to replay.

The legacy conditional/selected L4/L5 and module-contract receipt formats,
modes, semantics and requested-status labels remain unchanged. The new
mode labels aggregate and per-function requested statuses as L4.module
and L4.function:<name>.

Tests execute actual scalar match vs conditional tree and a changed arm,
with original VM trap-vs-return counterexample. Both canonical IR inputs
are tested; missing or changed explicit after input and manifest, wrong
pins, unknown coverage and incomplete mixed failure are fail-closed.
Independent guards reject altered coverage counts, query/domain hashes,
bad solver/VM authority, malformed or one-sided outcomes, equal outcomes,
out-of-domain model and forged aggregate status. This is report
reproducibility only; no certificate, signature/authenticity, source or
machine proof or general equivalence claim.
