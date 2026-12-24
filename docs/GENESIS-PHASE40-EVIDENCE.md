# Genesis Phase40 — scalar enum payloads, Go conditional Morph, verified package run, shared DUR parser and machine comparisons

Exact Phase39 parent: `11f243f6540787f9b819b0f9f33d9df9d820585e`. Experimental development, not full Alpha 1 or Stable. Previous stages remain separately staged until remote full/deep qualification passes. No changes were made to the released legacy or 2.1.5 branches, no device changes.

## Exact integrated local qualification

Linux x86_64, Rust 1.100.1, locked offline dependencies; six Astra 6.2 agents contributed implementation and independent checks, root integrated and retested. Binary SHA-256:

- `dur-genesis`: `36b6db911b56c6511fb0cec4ea85ccb70c374c90b331b7bca162093f8b0f327c`
- `dur`: `30e5ec74a9f54c8cfdb7549810c8b79a236c56e75f34d5913d2727a53c849cb1`
- `dur-next`: `111959af8fd6e0bf37a4dba60cc714d6abeb7c32fec5ff5d172a11c637d982d0`

269 focused compiler tests + 2 library tests + 8 formerly ignored native tests explicitly executed; zero failures, strict all-target Clippy. 226 Linux preview checks and 26 package unit tests.

- Immutable local enum payloads: typed concrete constructors up to four scalar fields, exhaustive terminal match, original source type-check, arguments evaluated in order even when ignored, selected arm only. Erased-arm calls fail closed. No payload ABI, dynamic payload selection or generalized Result/Option yet. Six independent constructor layouts, 1,584 positive comparisons, 138 intended mutant changes, 2,880 exact call-order comparisons, 24 trace equalities, 12 recovery cases, strict refusal and first-fault controls. Sixteen actual C/Rust/Go/CPython backend smoke cases independently confirmed. [Contract](adr/phase40-local-scalar-enum-payload.md).
- Go conditional scalar assignment import, explicit safe static witnesses and branch intersection; actual native Go 1.27.5, C/Rust/Python reexports. New independent Go 248 positive observations and 112 intended changes, seven refusals. Prior fieldless 2,172 positive/900 mutant and Rust 279/126 including exact previous wire; no unexpected divergences in combined 4,283 positive and 1,276 expected mutant changes. Tests are not proofs. [Independent tests](../tools/genesis/qa/ACCEPTANCE37.md) and [Go contract](GENESIS-GO-CONDITIONAL-MORPH.md).
- `typed package run-verified` executes only the exact pinned in-memory typed module, with an explicit external SHA-256 and fuel budget; no extraction/write/native execution or publisher signature assertion. Independent 16/16 exact doc/package interaction and no-write observations, including stale, tampered, wrong/recomputed digest cases. [Contract](adr/phase40-pinned-package-run.md).
- DUR-written scanner token triples feed a DUR-written bounded return-to-postfix parser; no repeated lexing. Exact native 840 pipeline + 1,002 old lexer observations, including authority/refusals and a previously detected mutant. Not full self-hosting. [Pipeline](GENESIS-SELFHOST-PIPELINE.md).
- Sentinel 179/179 actual local pinned LLVM 19.1.7 and Z3 tests, none skipped. Independent narrow six signed i64→Bool L5 x86_64 SysV ELF leaves, exact 9-byte native CMP/SETcc/store, selected bit mutations (432), 8,016 rejected truncated objects, 486 actual native/VM observations. Only admitted templates, not a general certificate or arbitrary executable verification. [Machine profile](../tools/genesis/sentinel/proof-l5-ir8-bool-cmp-elf.md).
- Studio 125/125 Node, 5/5 packaging tests; actual sandboxed bundled-layout Electron smoke `ok:genesis-pinned-package`, two independent packages return 42 and trap; wrong pin refused, file snapshots unchanged. Actual 1600x1000 screenshot from that exact build, native Mac and Windows preview CI pending. No installer signature claim.

All counts above describe their specific test lanes, not a language completion percentage. Cross-platform full release gates are pending. DUROS remains paused at the user's request.
