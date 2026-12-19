# Clean native reproducibility for DUR 2.1.4

The read-only workflow `.github/workflows/2.1.4-stable-repro.yml` runs on a push
to `release/2.1.4`, or manually for a selected ref and exact tree ID after the
workflow exists on the default branch. The candidate must have the frozen
tracked normative inventory and advertise the exact stable version, not
`2.1.4-dev`. A syntactically valid inventory is not proof of conformance.

On Linux x64, Windows x64, macOS ARM64 and macOS Intel two separate hosted jobs
each start a fresh source export, Cargo home and target directory. They use the
same pinned toolchain and independently validate the extracted stable ZIP. The
comparator requires the same environment fingerprint and byte hashes for both
binaries, every archive member and the complete ZIP. To retry, rerun **all** jobs:
observations are matched by attempt and cannot be carried forward. The workflow
uploads reports to Actions only; it does not upload a release or approve any gate.

After the workflow has completed successfully, a maintainer in the exact clean
candidate checkout can create the preflight-compatible receipt. Use a read-only
Actions token in `GH_TOKEN` or `GITHUB_TOKEN` for artifact downloads:

```sh
python3 tools/release/stable_repro_receipt214.py \
  --commit "$COMMIT" --tree "$TREE" --run-id "$RUN" --attempt "$ATTEMPT" \
  --output reproducibility.json
```

The receipt reader fetches the repository's [run attempt metadata](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run-attempt),
[attempt jobs](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt)
and [artifacts](https://docs.github.com/en/rest/actions/artifacts#list-workflow-run-artifacts).
It checks the GitHub-provided artifact digests, independently recomputes the
comparison from all eight observations and uses the real successful job and
artifact IDs. The receipt is bound to the exact commit, tree and attempt, but
is not a signing or publication authority. Preflight still compares receipt
bytes against the actual candidate release ZIPs, requires independent review
and never publishes automatically.
