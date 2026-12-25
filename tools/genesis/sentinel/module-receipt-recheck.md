# Complete module receipt replay (Phase66)

The existing independent receipt recomputation command now accepts the
explicit `module-contract` mode. It requires the caller to supply the
original canonical module or source, exact manifest file, compiler executable
and SHA-256 pin, pinned solver library, and requested timeout. The receipt is
only data; paths, pins, manifest contents, mode, function selection and
requested options never come from it. Module replay disallows legacy
L4/L5/Shield, function-specific and second-input arguments.

```sh
python3 tools/genesis/sentinel/sentinel_receipt_recheck.py receipt.json module.dur \
  --mode module-contract --manifest contracts.json \
  --compiler /path/to/dur-genesis --compiler-sha256 <explicit-pin> \
  --z3-library /path/to/pinned/libz3.so.4
```

The checker strictly reads and canonicalizes duplicate-free JSON, snapshots
the explicitly pinned Z3 binary, and recomputes the module contract report.
It compares *all* canonical report fields: compiler/input/IR and raw/canonical
manifest identities, inventory, per-function queries/witnesses/results,
coverage counts, and aggregate result. It checks consistency of recomputed
coverage independently: canonical sorted distinct function names, row order
and bounds, total/not_run counts, exact per-status counts, aggregate
VERIFIED/FAILED and each conclusive row's solver/precondition/query/contract
identity. FAILED rows must carry the exact pinned original VM identity.
Missing compiler authority or admission never yields a successful replay.

Status semantics deliberately distinguish complete and incomplete module
coverage:

* MATCHED (exit 0): every admitted function has a conclusive VERIFIED or
  replayed FAILED result and the entire report is canonically identical.
* MISMATCH (exit 3): complete recomputation is conclusive but differs. This
  says only that the supplied report does not match the explicitly supplied
  invocation; e.g., a changed manifest can legitimately differ. No attribution
  of tampering.
* MATCHED_INCONCLUSIVE (exit 2): exact recomputation of incomplete or
  inconclusive coverage, including UNSUPPORTED/UNKNOWN/not_run or a module
  with a checked FAILED row but another inconclusive row.
* UNKNOWN (exit 2): incomplete recomputation differs, a required authority
  is missing, invalid receipt/coverage, bad pins, or inability to replay.

The module mode does not silently inherit the legacy selected-function
recheck status policy; those existing paths remain unchanged.

Tests include actual VERIFIED and FAILED receipt replay, modified query/VM
pins, count, omitted/invented row, changed manifest, invalid/missing manifest,
mixed failed/unsupported coverage, strict duplicate and nonfinite JSON,
authority mismatch, forbidden legacy arguments, forged recomputed coverage
and CLI exit status. Solver and original VM are actually executed for
conclusive module rows using supplied pins; no proof certificate, signature,
receipt authenticity, source/native proof, or new trust claim is made.
