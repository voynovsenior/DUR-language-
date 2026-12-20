# Read-only stable candidate status

Run the following command against the exact DUR 2.1.5 candidate commit and tree:

```sh
python3 tools/release/track215.py --commit "$COMMIT" --tree "$TREE"
```

It shows the 17 tracked gates, whether the frozen normative and executable case
inventories exist, and the newest exact Actions run for each of the stable
specification, native build and reproducibility workflows. Use `--local-only`
for the tracked candidate without API lookups. A read-only Actions token in
`GH_TOKEN` or `GITHUB_TOKEN` can be used if necessary to read metadata.

The tracker reads one repository Actions list for the exact ref and filters runs
by commit, tree, canonical workflow and
`release/2.1.5` branch in the original repository. It distinguishes no matching
run, incomplete or failed runs, missing artifacts and unavailable API results.
For a successful attempt it confirms the expected job and artifact metadata,
including the actual run/attempt, job and artifact IDs and listed artifact
digests. An old successful run does not override the newest run's failure.
No workflow is dispatched and artifact bytes are not downloaded here; use the
[separate collection and verification procedure](DUR-2.1.5-RELEASE-BUNDLE.md)
to acquire and validate receipts.

If an assembled bundle and the independently approved protected digest already
exist, add `--bundle-dir "$EVIDENCE_DIR" --expected-bundle-sha256 "$PROTECTED_DIGEST"`.
This delegates to the existing full read-only bundle verifier; it never creates
an approval, tag or Release. A metadata-only tracker result is not proof of
stable eligibility, and every result leaves `publish_allowed` false.

GitHub interfaces used: [workflow runs](https://docs.github.com/en/rest/actions/workflow-runs#list-workflow-runs-for-a-repository),
[attempt jobs](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt),
and [run artifacts](https://docs.github.com/en/rest/actions/artifacts#list-workflow-run-artifacts).

## Draft fixture assertion gaps

`python3 tools/release/draft_inventory215.py --commit "$COMMIT" --assertion-coverage`
lists draft rules that do not yet have positive or negative assertions. Use
`--include-witnesses` to see the case IDs as well. A native or hosted program
with an expected nonzero exit is counted as a trap assertion, not a positive
acceptance. Portable transaction rows are classified by their primary source
assertion; the separate wire and runtime observations are not inferred from
this summary. The renderer-boundary index is separate: an over-budget
function stays accepted and uses the checked AST rather than becoming a
negative language example. The report indexes declared assertions only; it
does not run them, infer their normative applicability or verify a gate.
To execute both renderer-boundary cases through source and package entry
points, run `python3 tools/release/native_plan215.py --compiler /path/to/dur-next`.
It verifies the exact lowering and fallback messages with no external
toolchain, without building or running the user program.

## Roadmap trace (not acceptance evidence)

`python3 tools/release/draft_release_crosswalk215.py --commit "$COMMIT"`
checks [the draft crosswalk](release-crosswalk-2.1.5.json) against all four
original specification files and the roadmap. It indexes language
headings, EBNF productions, architecture and safety sections, and unchecked
roadmap items. Each entry names existing stable gate IDs, any related
development fixture families, and the work those fixtures do not cover.

The audit reads the exact Git commit and checks each source's byte digest.
Edits inside a heading, grammar production, paragraph or comment require
reconciling the entries before updating the recorded digest; renaming or
adding an indexed topic also requires changing its entry. An unchanged
digest is only a revision check. The audit does not claim that linked
fixture families test every production, execute tests, freeze rules, or
verify any of the 17 gates.
