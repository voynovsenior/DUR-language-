# Genesis IR4 experimental checkpoint

Parent `418325e78f1ca7393d944e287d18412ebb8b7296`. Linux x86-64, Rust 1.100.1, LLVM 19.1.7. Stationary final `dur-genesis` SHA256 `6e59324ae341697100f8e45829521e7cb7f9c58e46fb4ae9eb51828a02374bef` (debug info and incremental build disabled). Example `nested_demo.dur` returned 4 using 12 units of fuel. [ADR 0238](adr/0238-genesis-ir4-terminal-tree.md).

| Test | Result |
| --- | --- |
| All focused Genesis Cargo integration groups | 52/52 across 15 test binaries |
| Strict Clippy all targets | pass |
| Independent CLI acceptance vs baseline compiler | 91/91 |
| Trinity, 261 vectors × 7 actual execution routes | 1,827 observations, 0 mismatches, 21 expected overflow inputs, three structural roundtrips |
| Deliberately changed conditional on preflight | 252 expected mismatches (36 × 7); zero unexpected |
| LLVM final native x86-64 ABI check | 339 calls, 190 values, 149 expected traps without output overwrite |
| Cross-generated objects | Mach-O ARM64, ELF ARM64, ELF x86-64 |
| Static ARM64 Linux QEMU probe on this phase's LLVM output | 8/8 (not native macOS) |
| Prior IR1–3 wire and export samples vs exact parent | old wires/9 C-Rust-Python exports/6 metadata recoveries byte-identical; 9 LLVM texts byte-identical |
| Sentinel | 41/41; previous proven leaves retained, IR4 explicitly unverified |

These are finite tested observations (some overlap), not universal behavioral equivalence, general machine-code certification or coverage of all DUR. Full CI is separate from the focused suite. Native Apple Silicon Genesis application and M5 testing are not claimed.
