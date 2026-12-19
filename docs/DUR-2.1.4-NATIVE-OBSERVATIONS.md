# Native candidate observations for DUR 2.1.4

The read-only workflow `.github/workflows/2.1.4-stable-native.yml` runs on a push to
`release/2.1.4`, or by manual dispatch on a selected ref with the expected Git
tree ID (the workflow must exist on the default branch for manual dispatch).
No tag, GitHub Release, gate edit or upload to Releases is performed.

It first pins the event commit/tree and checks that the tracked normative inventory
covers all four operation families. This is a schema check, not an endorsement
that the language specification is complete. A missing inventory fails before the
native matrix. A development CLI is rejected even if the build succeeds.

A clean native job builds both tools and tests the extracted ZIP on Linux x64,
Windows x64, macOS ARM64 and macOS Intel. The last job fetches **this attempt's**
four artifacts, rejects missing/extra hosts, recomputes executable/member/ZIP
hashes, and compares them with the host's observation. Rerun **all** jobs together
if retrying; artifacts from different attempts cannot be mixed.

To recheck downloaded artifacts independently, retain the four named host
artifact directories beneath one directory and run from the exact clean checkout:

```sh
python3 tools/release/native_matrix214.py --commit "$COMMIT" --tree "$TREE" \
  --attempt "$ATTEMPT" --inputs observations
```

The resulting `native-matrix-observations.json` is **not** preflight's
`native.json`: it does not attest Actions provenance, produce job or artifact
IDs, or authorize publication. A separate verifier must bind the run, attempt,
workflow, jobs, artifacts and candidate hashes to trusted Actions records.
The matrix also does not replace independent rebuilds, full language conformance
or protected review. Do not copy fixture output into release evidence.
