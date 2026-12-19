# Preparing a local DUR 2.1.5 release bundle

Start with the exact candidate commit and tree. The 2.1.5 native and
reproducibility workflows must succeed on that same candidate. The normative
specification workflow must produce its own completed report. This procedure never
publishes a GitHub Release, creates a tag, or generates an independent approval.

## Retain the actual ZIPs

After a successful GitHub native Actions attempt, use a read-only Actions token
through `GH_TOKEN` or `GITHUB_TOKEN`:

```sh
python3 tools/release/stable_native_receipt215.py \
  --commit "$COMMIT" --tree "$TREE" --run-id "$NATIVE_RUN" --attempt "$NATIVE_ATTEMPT" \
  --collect-dir native-evidence
```

This retains the exact four nested ZIPs tested on the native runners and
`native.json` in a new directory. No binary or package is rebuilt. The
collector validates Actions metadata, archive digests, native checks and the
combined matrix before publishing the local files. The old `--output native.json`
mode still produces just a receipt.

## Assemble without approval

Put `specification.json`, `reproducibility.json`, and the separately obtained
independent `review.json` in a directory named `review-inputs` here. The reviewer
must have covered the retained ZIPs, receipts and the candidate's tracked evidence.

```sh
python3 tools/release/prepare215.py assemble --commit "$COMMIT" --tree "$TREE" \
  --native-dir native-evidence --reports-dir review-inputs --output-dir release-evidence
```

This revalidates the 17 tracked gates, specification and receipts against
the copied bytes. It writes the four stable ZIPs, the four reports,
`SHA256SUMS` (ZIPs only) and the canonical `bundle.json` into a new local
directory. It refuses to overwrite an existing destination, to accept unexpected
files or symlinks, or to stage a candidate when any gate is blocked. The bundle
manifest is written last and its reported hash is only a **proposal**.

## Verify the protected review

The external protected review must confirm the complete bundle digest separately.
Pass only that independently obtained digest, not a local checksum substituted
for approval:

```sh
python3 tools/release/prepare215.py verify --commit "$COMMIT" --tree "$TREE" \
  --input-dir release-evidence --expected-bundle-sha256 "$PROTECTED_DIGEST"
```

Verification reopens every report and asset, rejects a noncanonical or changed
bundle, and recomputes `SHA256SUMS` in exact filename order. A successful result
only shows eligibility for manual release review and always reports
`publish_allowed: false`. Private review or evidence reports are not intended
for GitHub Releases → Assets.
