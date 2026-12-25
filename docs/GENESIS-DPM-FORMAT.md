# Typed DPM project formatting check

`dur typed project fmt-check DIR` and `dur-genesis typed project fmt-check DIR` check the existing layout-only DUR formatter on all explicitly listed V2/V3 typed project sources in canonical manifest order. Reuses the existing canonical manifest and bounded regular-file checks, including final-root and file symlink/reparse refusal and aggregate 65,536-byte budget (including virtual LF separators). Both original and proposed formatted aggregate bytes bounded; each formatting result is checked for idempotence. No lock required or read, including a stale lock; no compiler admission, execution, package discovery, dependency fetching, or file writes. This is intentionally a pre-lock lexical layout check, not a type checker, semantic lint or full source rewrite. Existing single-file `dur-next fmt [--check] FILE` remains unchanged and is the separate explicit way to produce formatted bytes to stdout. Only manifest-owned sources are checked; unrelated files ignored.

JSON receipt `genesis-typed-project-fmt-check-v1` names each source, its original/proposed SHA-256 and status `clean`/`format_needed`; overall clean true/false, explicit layout-only scope and false lock/type/write flags. Exit zero if all clean, otherwise nonzero with complete JSON and diagnostic. Invalid manifest, I/O, UTF-8, bound or formatter refusal produces nonzero without partial receipt. `--out` unsupported for this read-only command. No source, lock, artifact or directory entry changes; existing DPM path policy remains (not race-proof hostile concurrent filesystem sandbox).

Independent black-box acceptance against previous exact `dur-next fmt --stdin` formatter compares per-file hashes/order/status and both CLI receipts, snapshots project directory identity/content/mode/mtime on success/failure, checks dirty and clean V2/V3, protected comments, stale lock ignored, ignored source, malformed manifest, invalid UTF-8, nonregular/symlink sources and root, aggregate bounds and write option refusal.

```sh
python3 tools/genesis/qa/dpm_format_oracle.py --dur path/to/dur --genesis path/to/dur-genesis --formatter path/to/prior/dur-next
```
