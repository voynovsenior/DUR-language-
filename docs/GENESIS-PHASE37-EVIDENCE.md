# Genesis Phase37 — bounded experimental qualification

Phase36 exact `f1b496223192583cc7b15fa051e2a5c2f36f7a33` full
[CI 831 passed / 0 failed / 6 explicit lanes](https://github.com/voynovsenior/DUR-language-/actions/runs/51620603668),
[dedicated qualification](https://github.com/voynovsenior/DUR-language-/actions/runs/51620603806)
and [native Studio on Windows and macOS](https://github.com/voynovsenior/DUR-language-/actions/runs/51620603711) passed.
Both development refs advanced without force, unchanged main and 2.1.5.
This checkpoint is an experimental candidate, not an Alpha-completion or stable release.

## Exact new local qualification

After cloud reset restored official Rust 1.100.1 components from their dated
manifest (all five SHA-256 verified), locked Cargo dependencies, official
Go 1.27.5 tar SHA-256 and actual Debian LLVM 19.1.7. Recovered six source
archives, rebased the loop module declaration without removing Phase36
DURchain, integrated fresh independent strengthening and retested the exact
combined compiler. Linux x64 debug binary SHA256:

- Genesis `d4d9e3097121672bc4169ccc34f8ed92ea687693d1290681f40d87e6ed008bac`
- legacy CLI `f028106a9c36baaadee1bc8ab10590fe94b293ec7d436e9cf0d41d6382e54f93`
- dur-next `3a0273a909d2651b2ee3fea4ce679516520b797e2e688ac05438845677bf3add`
- exact-source reference Genesis `ff92457a571490a229502428e6465e7b91c45e5f5422dce33f7ae99158735928`.

250 focused Rust tests and two project library tests passed; six explicitly
ignored external native lanes were run successfully, strict all-target Clippy
passed after consolidating duplicate test helper modules. This is local
qualification, not a completed full-frontend CI claim.

## Features and independent evidence

- Bounded literal range loops: 576 independent positives, 52 expected mutant
  changes; 904 fuel/trace comparisons, 22 clean refusals and 42 previous
  exact byte results. Actual VM and native C/Rust/Go/CPython representatives.
- Rust linear mutable-local source-only witness: 3,474 independent positives,
  1,380 expected mutant changes, 201 clean refusals; original native Rust with
  overflow checks both on and off. Native Rust importer tests 15/15.
  Across new and historical profiles: 24,878 positive observations, 4,177
  expected mutant differences, no unexpected, 117 chain checks and 18/18
  oracle groups. The exact candidate and reference SHA were confirmed again
  after execution; expected refusals require normal diagnostic exit status.
- First real self-hosting component: an ASCII lexical scanner written in DUR
  Next itself. Native compiled scanner SHA256
  `1d435aad6c41179e9073c7241e4a4353116a4fcf0183f13654ec01cdb8b39f23` from
  integrated dur-next, 1,000/1,000 byte fixtures (256 accepted, 744 refused)
  plus 2 read-authority/missing-file checks. Intentional lexer error detected.
  This is not a full parser or bootstrap compiler.
- Sentinel 162/162 actual local tests, no skips; exact pinned Z3 and real
  LLVM 19.1.7/native x86. New terminal-tree profile: eight actual UNSAT
  equivalent and eight SAT counterexamples independently evaluated and
  replayed on the exact VM. Solver-relative equivalence, not proof
  certificates, whole-program correctness or arbitrary machine validation.
- Studio opt-in live diagnostics: 119/119 Node, 5/5 package tests; actual
  sandboxed Linux Electron 45.8.2 GUI `ok:genesis-live-diagnostics` using
  the exact compiler. Correct error byte 40 maps to line 2/column 20;
  stale document diagnostics cleared. New GUI screenshot captured from
  real Electron content, not a mock. No native M5/Windows claim until CI.
- Portable preview adds actual loop/mutable-Rust examples, exact archive
  inventory and smoke gates. Linux x64 preview 222 checks, Windows harness
  253 checks executed on Linux only; 26 package unit tests.

[Semantic ADR](adr/0263-genesis-bounded-ranges-rust-mutation-selfhost-diagnostics.md)
· [Self-host scanner](GENESIS-SELFHOST-LEXER.md)
· [Independent QA](../tools/genesis/qa/ACCEPTANCE34.md)
· [Terminal tree proof scope](../tools/genesis/sentinel/proof-l4-ir8-scalar-terminal-tree-qfbv-z3.md).

DUROS stays paused at delivered 0.1.21 while Genesis is prioritized. No
new stable installers, physical device, general Rust source conversion,
full OS authority enforcement or broad performance claim.

First dedicated CI attempt failed a historical `acceptance22.py` expected
refusal: the previously unsupported explicit mutable Bool local is now
intentionally admitted. The test-only successor adds a narrowly named
candidate flag, verifies native Rust and all three VM routes including
old-reference rejection and canonical recovered IR. Actual full
acceptance22 rerun on unchanged candidate/reference pins passed, including
74 clean refusals and nine new VM observations. An independent scan of
292 static historical refusal fixtures found only the three already
accounted Phase37 admissions. No compiler, proof tool or Studio behavior
was changed; this successor must still pass exact full and dedicated CI.
