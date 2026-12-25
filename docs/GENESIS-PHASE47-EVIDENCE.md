# Genesis phase47 — C range import, independent resource model, DCL1 chain and typed branches

Experimental development checkpoint, not Stable. Parent `11cec357af34d6678a66f0c0bdc4bde027678cf4`.
Exact locally built binaries (Linux x86_64, Rust 1.100.1, Go 1.27.5, LLVM 19.1.7):

- `dur-genesis` SHA-256 `2a8bf76f72ddc9db1d2d48206b258155145612b68135884b0b7129525c22195c`.
- `dur` SHA-256 `6a6295aec81da95c5eed04ca1a4ff0d19fc5c57b3f943c476de68ca4a8c521a1`.
- `dur-next` SHA-256 `02a571519dce332061ab880361b85745212b07bb0f072ff4ba106f0f11ed6efd`.

The C11 frontend now imports a bounded canonical range with literal signed bounds, fresh induction variable, and supported scalar writes; arbitrary C loops, undefined behavior and wider C language constructs remain refused. The authored gate ran 257 controls and 257 mutants across 1,542 VM observations, 1,028 original native C11 runs at O0/O2 under UBSan and 136 native exports, with 256 intended changed vectors and zero unexpected differences. The independent gate separately exercised 1,017 control observations and 1,017 mutant observations including C/Rust/Go/Python native reexports, with 720 expected differences and no unexpected differences. Prior C conditionals: 1,206 + 1,206 observations, 486 expected changes. Prior Go ranges: 904 + 904, 640 expected changes. Unsupported imports do not produce output.

DUR Shield gained an independent logical live-scalar-slot model: 222/222 Sentinel tests (pinned local solver/LLVM; no skipped tests), including 89 actual VM runs and resource/refusal cases. Additional case: return 42 with fuel 12 and peak five slots; cap four refused. DPM: 64 identical prior receipts including 48 capped and 16 uncapped; 168 refusal groups, 48 admitted and ten unchanged snapshots. The scoped model is not a general memory-ownership proof or machine-code certificate.

DURchain DCL1 local immutable append: 3,016 native cases, 16 replay operations, three authority/pure checks. No consensus/network, wallets or public-chain claims.

Self-hosting: bounded typed branch frontend implemented in DUR, 997 independent native groups and eight direct checks; all earlier self-hosting files byte-identical. Not full self-hosting.

Rust focused tests 284 plus two project library, one slot guard, one object header test in each CLI, strict Clippy. Actual pinned LLVM object CLI 28 checks, including Linux native x64 link/run, ARM64 ELF/Mach-O structural validation only. Linux preview 226 checks. Studio 138 Node tests, six packaging tests, bundled real Electron GUI smoke with aliased TMPDIR returned 42 (marker `ok:genesis-shield-slots`). No native M5/Windows GUI acceptance implied.

Machine-readable results: [phase47 evidence directory](evidence/phase47/). CI must independently qualify the branch before fast-forward of the primary development branch.
