# Verify an unchanged exported project (experimental)

```sh
dur-genesis typed project verify-morph my-project --to c --lock-sha256 HEX --target-dir my-project-c
dur-genesis typed project verify-morph my-project --to rust --lock-sha256 HEX --target-dir my-project-rust
```

This is read-only exact regeneration, not formal semantic equivalence. The independently selected original lock SHA-256 pin, original canonical manifest/source snapshot, and exact built IR are checked first. The same canonical project renderer independently recomputes **all** expected C11 or Rust project artifact bytes and the original `morph.json`. The verifier then requires the target directory to contain exactly those expected regular files and no others. It checks every file byte-for-byte, including source IR/lock/manifest sidecars and output metadata, rather than trusting digests provided by a potentially edited `morph.json`. A matching source pin cannot conceal edited output, even if its metadata was rewritten to agree with the edit.

Use a clean exported directory before native compilation. Extra artifacts (including a native executable, Cargo.lock or target build directory), unexpected subdirectories, missing files, changed bytes, and symlinks/reparse points are refused. Build elsewhere from an unchanged copy when exact export verification must remain possible. The verifier never removes anything or repairs a changed target. An edited project is not necessarily incorrect; this operation only verifies exact correspondence with the deterministic export. Testing/semantic equivalence of edited programs is a different task.

On success, the deterministic JSON report `genesis-typed-project-morph-verified-v1` includes original lock SHA-256, regenerated morph manifest SHA-256, exact verified file count/total bytes/member digests, and the original export provenance. `verified:true` and `exact_membership:true` mean every expected byte matched; `proof:false`, `executed:false`, and `wrote_files:false` are explicit. This is not a signature/authenticity claim, machine-code validation, mathematical proof, or OS sandbox. The existing DPM local concurrency model applies; parent path aliases and hostile concurrent changes are outside the claim.

`tools/genesis/qa/acceptance66_verify_morph.py` independently tests exact regeneration, forged metadata, edits/missing/extras/symlinks, wrong pins, stale original data, prior converter/IR/output byte identity, and actual native build products being refused after successful verification. Native builds in the harness are separate explicit test actions, not verifier behavior.
