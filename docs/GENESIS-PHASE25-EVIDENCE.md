# Phase25 — typed source / metadata Morph and typed DPM UI

Base f5f9e0976e95e73f9e47c6be4acc6fdeec6cdc24. Exact local Linux x64 debug
Genesis SHA ae18beccd8b3e04f0b96d44b731e2de7997119a8209fb4c8ca511927de912905,
dur 73ba8e382c49266a2c8d26f3902f78b0b97431169fe50c2979effb7950997f22,
dur-next 2a59bfc27a974c8d78703afadee7b5d06b8fde081e0880a74966278ca1e71df8.
Reference exact reconstructed Phase24 SHA
2d2f0c67d99b99d5ff9b96286dcca736a59a5cc412678f8e73384d13fedcd6b6.
Official Rust1.100.1, five components and eleven locked crates verified;
official Go1.27.5 and LLVM19.1.7 SHA verified.

- Strict separate C11 source-only Bool input and Rust source-only Bool/i64
  fragment; actual typed frontend re-admission, no automatic fallback.
  C nonnegative portable main literal, safe Boolean promotion, no implicit
  integer truthiness, effects, macros, recursion, unparenthesized comparison
  chains, or general C arithmetic. Rust typed fragment entry uses i64
  result, not valid host Rust main: native test adapter renames entry only.
  No general source import, FFI/libraries, OS exit-code equivalence or
  arbitrary foreign UB handling.
- Separate unchanged exact source+canonical IR8 metadata reconstruction of
  C/Rust/Python/Go; any mismatch or edit refused, source re-lowering structure
  checked, no target execution. Not a binary decompiler.
- Studio explicit DPM legacy vs typed profile selection, selection authority
  bound main-process to profile, read-only fixed bounded test runner,
  cancellation/staleness and cross-profile refusal. Actual two locked
  demo projects (each 2/2), fixed explicit test executable. No typed DPM UI
  provisioning or dependency management. [ADR](adr/0251-genesis-typed-source-and-metadata-import.md).

## Local actual evidence
- 158 focused Rust passed, 4 explicit ignored external gates separately
  executed and passed, 2 private DPM lib tests; strict all-target Clippy.
- C importer: 14 admitted fixtures; actual 14 original and 14 native
  exported C runs with UBSan; >45 fail-closed cases. Rust importer 3 groups,
  actual native Rust debug/release valid cases matched VM, 5 prior typed
  groups. Metadata 2 groups covering exact four languages and mutations.
- Independent acceptance22: 485 input vectors ×4 routes (actual native
  original C11 UBSan/Rust checked, imported typed VM source, canonical IR,
  recovered source): **1940/1940**; mutant 1940 observations, exactly
  144 intended differences and no unexpected; 77 clean refusals, 165
  named group assertions, native original bodies unchanged apart from
  entrypoint name in harness, recovery and no-clobber. 4 oracle tests.
- Independent additional strict C11 and Rust2024 / exact metadata
  acceptance22_extra: 67/67; previous acceptance20 2410/2410,
  acceptance21 411/411, Sentinel 96/96 actual (prior narrow proof scope;
  not general typed-machine proof).
- Linux portable182, extracted local qualification test ZIP156 checks,
  50 members (synthetic commit, not distributed); Windows harness213
  on Linux, not native Windows. Package26, Studio layout5.
- Exact final official Electron45.8.2 Linux x64 real sandboxed renderer/IPC,
  Node62/62 no skips, exit0 marker ok:genesis-typed-dpm SHA
 429f92c20c2bf0d5c70f4c29093624ae5c828295919402089b836b7229f5cedb.
  Exact embedded compiler hashes unchanged before and after. Typed v2
  pass2/2, fail1/3 including division trap, legacy compatibility, cross-
  profile refusal both directions, invalidate/cancel/no writes, old Run and Morph
  smoke. Both actual packaged demo test suites separately executed.
  No native Mac/Windows qualification for exact Stage25 yet.

Prior exact phase24 full CI 738 tests passed, zero failed, three
external gates separately passed; dedicated qualification passed.
Both dev branches promoted. Previous native Studio stage24 Mac and Windows
actual extracted smoke passed. No stable certification.
