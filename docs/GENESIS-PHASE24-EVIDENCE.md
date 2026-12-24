# Phase24 — explicit typed project and Studio execution

Base: 4cd8770bbe83919f294383e4e223b3cc04ecd6a2. Exact local Linux x64
debug compiler SHA-256 2d2f0c67d99b99d5ff9b96286dcca736a59a5cc412678f8e73384d13fedcd6b6.
Legacy CLI e6a87893fce99d5b9dd31c0b54337b2c1b568aca994912563180c22d03aebb17;
legacy next 2f79dd69ef106ca6bc6f216ba46b956043f20c062e6fe425f081217c9a62d806.
Pinned Rust 1.100.1, official five components and eleven locked crates
verified. Exact stage23 source reference rebuilt independently with a
different debug configuration (SHA c09f0a4eb9cb007aff8add255dd118f3fa16f7cfce2b69893ebc156cb1ce3554).
No existing source or release branch replaced.

## Added

- Typed local DPM v2 manifest and lock, explicit typed new/project check,
  run, build, test and aliases, SHA-256 exact source/manifest/IR, no implicit
  profile fallback, no overwrite. Main returns typed Int42. Tests are
  bounded nullary i64 only. [ADR](adr/0250-genesis-typed-project-profile.md).
- Real Studio execution profile selector (ordinary DUR vs typed IR8),
  typed check/run/trap/refusal with fixed argv, source/output/fuel/time
  limits, explicit user selection and no automatic fallback. Existing
  legacy DPM UI remains separate; typed DPM is CLI only.
- Independent [L4 Bool checker](../tools/genesis/sentinel/proof-l4-ir8-bool.md):
  exactly all Boolean vectors (0–8 arguments), pure leaf, no memory,
  arithmetic, calls or branches. FAILED provides concrete counterexample.
  No native machine proof; no fuel/trace or whole-program certification.
- Independent [Trinity IR8 differential harness](../tools/genesis/TRINITY-IR8.md):
  1584 handwritten-oracle vectors (960 Bool,359 Int,265 traps), eight
  actual routes: VM source/IR/recovered, native C UBSan/Rust/Python/Go,
  native LLVM19 x64 linked object and typed byte ABI. 12672 positive
  observations, zero discrepancies, canonical recovery structure pass.
  Deliberate flip mutation: exactly 245 expected mismatches per route,
  1960 total, zero unexpected; optional LLVM separately invoked.
  This finite differential test is not a formal proof.

## Local verification

| Gate | Actual |
|---|---|
| Focused Rust | 151 passed, 3 external gates explicitly executed separately and passed; 2 private DPM lib tests passed |
| Clippy | strict all targets passed |
| Independent acceptance21 | 411/411 (397 DPM and 14 L4), actual VM counterexample |
| Prior independent acceptance20 regression | 2410/2410 actual incl typed foreign and LLVM |
| Sentinel tests | 96/96 actual incl prior LLVM fixture; typed leaf proof only |
| Trinity IR8 | 12672/12672 finite positive; mutant 1960 intentional, no unexpected |
| Linux portable | 176 checks |
| Linux extracted local test ZIP | 146 checks; 48 members, synthetic commit label, not distributed |
| Windows harness on Linux | 207 checks, **not** native Windows |
| Package unit tests | 26, Studio package layout5 |
| Studio | 50/50 Node, official Electron45.8.2 Linux x64 actual sandboxed GUI |

GUI exact binary hashes checked before injection, inside App Resources,
and after actual execution. Marker `ok:genesis-ir8-run`, SHA-256
a2e413d3b3aa5145efdb610552bf4d1ce48dde5899e6f49671fdc1e01c369b6d.
Typed Check/Run42, division trap, type/generic refusal with empty output,
recovery, explicit switch to legacy, prior Morph C/Rust/Python/Go and legacy
DPM pass/fail/cancel. Package smoke also runs real typed CLI project.

No native Mac or Windows qualification for this exact stage yet. No
stable release, OS sandbox, complete package manager or whole machine
verification claimed. Source build and independent checks are reproduced
by the dedicated phase24 CI workflow.
