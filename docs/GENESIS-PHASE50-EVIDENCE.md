# Genesis phase50 — Python range joins, DMP1, CIB3 trace, ordered-select proof and DPM Studio

Development checkpoint, not Stable. Parent `9e1eb44cdafc1236fbb2314ae5358cc48deb709b`.
Exact locally built binaries (Linux x86_64, Rust 1.100.1, Go 1.27.5, LLVM 19.1.7):

- `dur-genesis` SHA256 `c7031194ed588cdf56e3695c05e5a72684eafd6e1d736f9ce43741d2e3221166`
- `dur` SHA256 `27e23401326d3edb5db7a439f99539baf6c6a4f67096dff909a55e839fa3ca6e`
- `dur-next` SHA256 `b13db75ac1f8abc3d3f1de175db4b9dbbfa9729e149421037b0a7d6043e907a1`

Python Morph: sequential bounded literal ranges with conditional root writes
and safe induction-name reuse; reject cross-loop/stale index leakage. Authored
259+259 vectors, 1,554 VM observations, 518 actual CPython observations, 152
native C/Rust/Go/Python reexports, 256 intended changes, seven exact old wires,
two recovery and ten refusal checks. Independent 696+696 observations,
296 intended changes, actual native CPython, VM source/IR/recovered and four
native exports; seven prior examples and two previously supported if-for-if
wires unchanged, four old refusals now newly admitted, 16 negative no-write
controls. Historical Python range 904+904 (640 intended); Rust range1017+1017
(720 intended), all zero unexpected differences.

Native DUR SDK DMP1 canonical Merkle inclusion wire: 4,103+2 actual tests,
includes 272 encode and 272 roundtrip, 1,904 changed inputs, 1,385 malformed
and 270 wrong claim. Earlier Merkle2521+2 native regression byte-identical.
Caller still independently supplies trusted root and claim. Not consensus.

Native DUR CIB3 Time Machine trace: 637 paired traced/plain programs, 5,722
actual events in each direction, 362 terminal traps, 32 malformed and four
scope checks. Prior VM1,156 and wire139 groups fresh pass; emitter/inspector
exact bytes. Reverse is replay of recorded events, no false re-execution or
native debugger claim.

Sentinel selected four ordered signed i64 conditionals, a strict ARM64
CMP/CSEL or x86_64 CMP and exact inverse short-Jcc with disjoint return
arms. Independent 324 native x64+VM+math cases, 648 flags interpretations,
1,184 selected machine bit mutations refused. Actual pinned LLVM emitted
ARM64 Mach-O and x86_64 ELF, exact matching receipts VERIFIED and one-bit
mutations FAILED in both formats, certified=false. Full 229/229 Sentinel
tests, no skips. No physical ARM execution or blanket certification.

Studio local verified DPM registry UI implements real publish, verify, explicit
VM run and budget refusal, no clobber and exact source/package comparison.
141 Node +18 packaging tests, two actual bundled Electron GUI runs with marker
`ok:genesis-local-registry`, VM42. Native installer smoke now requires this
marker. Real native Mac/Win Studio ZIPs verified on Phase46; newer installer
CI pending.

296 focused compiler tests +4 project/lib/bin, strict Clippy, pinned native
LLVM object CLI28, Linux preview226. [Machine-readable evidence](evidence/phase50/).
