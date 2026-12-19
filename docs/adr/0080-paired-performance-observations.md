# ADR 0080: Collect scoped-edit observations from a pinned build pair

The paired collector checks out neither revision in the active worktree.
It creates independent clean exports and build trees for two full Git
commit IDs, builds both with the same pinned native Rust, and measures both
with this checkout's existing scoped-edit harness. The Rust compiler on
PATH must be the one selected for the two builds so the untimed native
oracles use that toolchain. Both reports and exactly the measured compiler
bytes are retained with their digests, commit/tree IDs and measurement order.

Run on the intended machine with a preinstalled pinned toolchain:

```sh
python3 tools/perf/observe_pair215.py --baseline "$BASE" --candidate "$HEAD" \
    --samples 21 --modules 24 --output edited-source-observations
```

Use a dedicated machine, set `--runner-id` only if you operate that runner,
and consider repeating with `--order candidate-first` to check measurement
order effects. A shared-host run without `--runner-id` is telemetry only.
The collector always reports that threshold approval is absent. The
existing `release_compare215.py` needs an independently approved policy
digest and exact baseline report selection before a regression decision.
The retained `*-compiler.bin` files are byte evidence for that comparator,
not an installation or application launch mechanism. No release gate is
satisfied by the collector alone.
