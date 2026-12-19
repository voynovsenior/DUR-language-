# DUR 2.1.5 native and reproducibility receipts

These workflows use the exact 2.1.5 candidate commit and tree:
- `.github/workflows/2.1.5-stable-native.yml`: real ZIP builds and runs on the four native hosts.
- `.github/workflows/2.1.5-stable-repro.yml`: two independent clean builds on each host, comparing the tested archive bytes and build environment.

Trigger them with the same commit at `release/2.1.5`, or dispatch individually with the exact tree ID after the workflows exist on the default branch. The version selectors reject old 2.1.4 outputs, 2.1.5 previews and candidates without a tracked frozen 2.1.5 rule inventory. Rerun **all** jobs together after a failed attempt: no artifact from an earlier attempt is accepted.

After both workflows finish successfully, use a read-only Actions token (available to the commands as `GH_TOKEN` or `GITHUB_TOKEN`), an exact clean candidate checkout, and the actual run IDs and attempt numbers:

```sh
python3 tools/release/stable_native_receipt215.py --version 2.1.5 \
  --commit "$COMMIT" --tree "$TREE" --run-id "$NATIVE_RUN" --attempt "$NATIVE_ATTEMPT" \
  --output native.json
python3 tools/release/stable_repro_receipt214.py --version 2.1.5 \
  --commit "$COMMIT" --tree "$TREE" --run-id "$REPRO_RUN" --attempt "$REPRO_ATTEMPT" \
  --output reproducibility.json
```

Receipts use the official GitHub Actions API records and artifact digests. Native verification reads the ZIPs again, checks each exact host job and the combined observation, and writes preflight's `native.json` only if all four archives agree. Reproduction verification recomputes the comparison from eight independent lane observations. Neither command can approve, sign or publish a release. Preflight still requires separate candidate ZIP files, full conformance and protected independent review.
