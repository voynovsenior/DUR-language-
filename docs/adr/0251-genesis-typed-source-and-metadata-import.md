# ADR 0251 — explicit typed Morph imports

IR8 imports are distinct from legacy IR1–7. The metadata-assisted lane
`dur-genesis typed import TARGET --from c|rust|python|go --ir INPUT.durir`
accepts only canonical typed metadata and the exact unchanged text of the
matching typed exporter. Inputs are never executed. Every edit including
whitespace is refused. Recovered DUR is checked by re-lowering for
identical typed signatures and operation structure, not identical
source spans. This is reconstruction with an IR sidecar, not native
binary decompilation, library migration, identity signature, or general
equivalence proof.

The independent source-only lane
`dur-genesis typed import-source TARGET --from c|rust` recognizes only
strict admitted scalar Boolean source fragments; the full generated target
helper runtime is not part of this grammar. Reject unknown syntax/types,
foreign effects, arbitrary integer truthiness or unsafe C/Rust behavior;
re-run the actual typed DUR frontend and canonical IR validation.
No fallback to legacy on failure. Python/Go source-only import remains
unsupported, distinct from exact metadata-assisted recovery.
