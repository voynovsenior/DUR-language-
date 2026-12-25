# Genesis phase49 — Rust ranges, local package registry, Merkle SDK, CIB3 VM

Development checkpoint, not Stable. Parent `93b0efb50a8b393e9d7849b418728422686861e5`.
Exact Linux x86_64 local binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7):

- `dur-genesis` SHA256 `bd5d45c39f36a7013c49bfc68d5539fcc6135a74b90e0cc9705947a3463d7804`
- `dur` SHA256 `6f6d8df428eaf484e8515cd03050920a6939c254f4c33d89967c8359df5ed956`
- `dur-next` SHA256 `2ecbe814239c695c4e5ff77de6ad3f3e4b0f27d5514bfa0cdfe930240c6484fe`

Rust Morph: canonical bounded literal ranges with admitted scalar root writes
and combined conditional root writes. Authored finite gate 261 control +261
mutant vectors, 1,566 VM observations, 1,566 original native Rust observations
with checked debug/checked optimized/unchecked optimized, 168 native reexports,
256 expected changes; seven old source/wire exact, two recoveries, 11 refusals.
Independent 1,017 +1,017 observations (720 intended mutant differences),
including actual native O0 checked and O3 unchecked, source/wire/recovered VM,
and C/Rust/Go/Python native reexports. Historical Rust conditional 279+279
with 126 intended changes. Previous mixed range joins 609+609, 259 expected
changes, now exact six mixed wire pairs and two prior admissions preserved.
Zero unexpected differences.

Local DPM digest-addressed registry: both CLI binaries actual publish/verify/run
against separately pinned digest and fuel/optional logical-slot caps. Independent
V2/V3 gate: four admissions and bytes exact, 32 previous direct receipts and
32 registry receipts byte-identical; 28 bad publications, 40 refused accesses,
eight same-name corruption refusals, four tampered no-clobber checks, eight
malformed repinned access refusals, 20 symlink refusals, 12 concurrent publication
races with exactly one winner, and two unchanged source trees. Duplicate refusal
preserves existing entry and directory metadata. No remote registry, code
signature or OS isolation claim.

DUR native Merkle proof SDK: exact 2,521 checks +2 authority, native binary
bit-identical to earlier gate; DSM1 regression 2,051+3 including RFC8032.
Bounded proof profile, not a consensus or public network.

CIB3 independent VM written in DUR: 880 terminal outcomes including 513 exact
trap indices, 274 malformed wire refusals and two authority cases (1,156 groups).
139 prior wire groups reproduced; earlier native emitter/inspector binary SHA
exact. Not full self-hosting.

294 focused tests +4 project/lib/bin, strict Clippy, actual pinned LLVM object
CLI 28 tests, Linux preview 226 checks. Sentinel 224/224 with actual pinned
solver/LLVM. Studio 138 Node +18 packaging and actual bundled GUI returned 42
with marker `ok:genesis-shield-slots`. Mac/Windows native ZIP Studio CI passed
for Phase46; newer native installer CI pending. No general proof or Stable
claim.

[Machine-readable evidence](evidence/phase49/).
