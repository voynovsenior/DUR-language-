# Genesis phase51 — Go range joins, authenticated transition, CIB4 unary, constant select and registry restore

Development checkpoint, not Stable. Parent `3d311a4a0f1c49cbdebc79c92237c0f88e052e19`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7):

- `dur-genesis` SHA256 `c1cd38540f54aece6b4ad723997cec103874ebc2249687380c0b3b805e579e99`
- `dur` SHA256 `44a4269aead41e6dd076673e0d1864729094c50f7db39d67326525c6995da47f`
- `dur-next` SHA256 `51ff5454314c1504ee2e80ef0d4215e1dfd4530ed820092ebb32f4bf71acc5de`

Go Morph sequential bounded literal ranges mixed with root conditionals,
strict Go lexical induction scope. Authored259+259 vectors, 1554 VM,
1036 original native optimized/unoptimized Go, 152 native reexports,
256 expected changes; seven old wires exact, two recoveries, nine refusals.
Independent783+783 observations including actual native default/disabled
optimization, source/wire/recovered VM and four native reexports, 333
intended differences, four former refusals now supported, two previously
supported if-for-if wires exact, seven older exact, 16 negative no-write and
six recovery checks. Historical Go904+904 (640 intended), historical Python
mixed696+696 (296 intended; six exact prior mixed pairs and eight old examples).
No unexpected differences.

Pinned local DPM complete restore into new directory (independent V2/V3):
16 exact restored trees (source/manifest/lock/IR), 32 old project verify/run
receipts unchanged, 20 wrong-pin/budget/traversal no-write, 16 existing
no-clobber, four empty existing refusals, 12 symlink, four malformed repinned,
four tampered, two original package+registry complete snapshots unchanged.
Registry restore does not execute; explicit subsequent project check/run is
separate. No remote installation, no atomic multi-file transaction guarantee.

DUR native signed manifest transition independently verified, with trusted
predecessor commitment, signer key, target and strictly monotonic revision;
1340+2 cases (81 accepted,1259 refused,16 chained transitions and32 replays
refused). DSM1 2051+3 and DMP1 4103+2 regression with exact native hashes.
Not a physical device updater or consensus.

Native DUR CIB4 unary expressions: checked i64 negation and logical not,
typed whole-branch checking prior to selected execution. 1182 groups, 529
canonical runtime results including146 overflow,635 source refusals,14
malformed wire,4 scope; mutant caught. Fresh previous CIB3 wire139, VM1156,
trace637 paired +32 invalid +4 scope,5722 events per direction; all four
prior native binary hashes identical. Not full self-hosting.

Sentinel exact scoped conditional positive ascending u16 constants (6
signed/equality predicates, actual ARM64 MOVZ+CSEL/CSINC and x64 inverse
short-branch + exact immediate stores), 648 actual native x64+VM/math pairs,
1296 decoded flags/literal comparisons,3328 selected instruction bit mutations
refused. Real generated both targets verified in scope, one-bit mutants
FAILED; certified=false. Entire 234/234 Sentinel suite no skips.
No physical ARM execution or blanket machine proof.

Studio 141 Node+18 packaging tests, two actual bundled Electron GUI runs
with marker `ok:genesis-registry-restore` and VM42. Real restore panel
separately verifies restored byte inventory and refuses existing destination.
Primary development branch promoted to Phase46 after full/dedicated CI passes;
actual native ZIP Studio Mac/Windows Phase46 verified, newer install CI pending.

299 focused tests +4 project/lib/bin, strict Clippy, pinned native LLVM object
CLI28, Linux preview226. [Machine-readable evidence](evidence/phase51/).
