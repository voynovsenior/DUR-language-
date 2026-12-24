# Genesis Phase28 – bounded experimental qualification

Parent exact `2d3a2b1c6a89d7ea13263ff45d4d407130d099b5` (Phase27). Dedicated
[qualification](https://github.com/voynovsenior/DUR-language-/actions/runs/51598915025)
and [full frontend](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914898)
both passed (761 passed, 0 failed, 5 separately gated external tests).
Both development refs fast-forwarded. Prior Windows Studio DPM test fixture
canonicalization was verified on real Windows: [native Windows and Mac
Studio run](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914890),
Windows 68 passed/4 platform skips, macOS 72 passed/no skips, both 21
extracted native application checks. Mac [artifact](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914890/artifacts/17774541775),
122910711 inner bytes SHA256 `d1ebd47c0828eb9946a6232029c6337acbd1340d67ccdf0deee7e0ea0047db9f`;
Windows [artifact](https://github.com/voynovsenior/DUR-language-/actions/runs/51598914890/artifacts/17772754025),
160266684 inner bytes SHA256 `e94a99d7b0d00e1d50ef4b172453746ccb7b359fad6bb947b7db15c4dd4c04be`.
Neither is signed/notarized or tested on the owner's Mac.

## Phase28 actual Linux qualification

Pinned Rust 1.100.1, Go 1.27.5, LLVM 19.1.7. Exact debug binaries:

- dur-genesis `ed38954158d037f37a861d7cf4629f48345414f50f63eb7f35f02b1700a09366`
- dur `dccd4d33d095c7ea74f96da9f543543127a1ac755a6cf91cf0ef188b2207b116`
- dur-next `79847735b6ebdd8869bbb3a82479ccbaaeff761423ed17251174d9bd3dff4551`
- Parent Genesis reference `81918a725209992f92b7b5edc42bb0374fe1b1d277617ceb36ceb51b6406247d`.

177 focused Rust tests pass, zero failures; 5 separately gated external
Go/C/Rust/Python tests all passed, 2 extra project lib tests, strict Clippy.
Bounded generic two-type specialization: 7/7 Rust groups, independent actual
C/Rust/Python/Go 38/38 isolated checks; exact previous single specialization
wire preserved. Typed mixed Python: 45 VM fixtures and 90 CPython original/
exported executions, 23 previous source and 23 IR byte equal, no legacy changes.

Independent acceptance25 on exact integrated binaries: 12,320 positive
observations across 8 generic and 4 Python routes, zero discrepancy; mutant
12,320 observations with 2,208 expected differences, none unexpected; 494
named assertions including 384 direct specialized function VM comparisons,
canonical recovery, handwritten monomorphic structure, 17 generic and 37
Python refusals, 127 concrete functions admitted/129 refused, 13 old byte
compatibility checks, independent oracle 4/4. Supplemental native Python
reexport 188 positives and 16 intended mutant discrepancies across all C,
Rust, Go and CPython routes, no unexpected. Combined 12,508 positives and
2,224 intended mutant differences. Finite tests, not proof of arbitrary code.

Sentinel L4 new explicitly limited immutable-root-Bool local profile v3:
106/106 actual test groups (LLVM generated unsupported fixture included),
256-input parity oracle, 127-slot operation boundary, 15 malformed wire
controls, actual compiler three variants and 24 VM oracle comparisons.
No whole program, arbitrary machine code or general memory-safety proof.

Studio IR8/LLVM inspection: 78/78 Node, 5/5 package units, real official
Electron 45.8.2 Linux x64 isolated sandboxed BrowserWindow and renderer/IPC
smoke `ok:genesis-ir8-inspect`; marker SHA256
`5977d50588ff1d71e27ba86f6a0e15e722729f4d530d275b03c6e1bb668de1ce`.
Exact IR8 and all three architecture triples, refusal/stale clearing,
recovery without touching editor/tabs, all previous feature gates. No
machine proof or native Mac/Windows Phase28 claim (CI pending).

Portable native Linux preview 194 checks; Windows harness on Linux 225
(not Windows native evidence). Local synthetic-commit package test, not
published as release: 167 extracted smoke checks, 56 members. 11 package
unit tests incl Windows, broader tool groups 93 passed + 6 explicitly
skipped when optional toolchain env absent. Prior proof and legacy regression
retained in dedicated CI. Native Phase28 CI pending at publication.

Separate DUROS host source 0.1.14: real signed checkpoint successor with
independently pinned old/new checkpoint and signer; CAS current journal
head, no-clobber atomic publication, old checkpoint immutable, tamper and
stale refusal. 102/102 host groups, seven new signed successor groups, three
actual parent Genesis compiler checks (exact SHA above). No actual OS boot,
Android application change, device operation or automatic state advance.
