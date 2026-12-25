# Genesis phase52 — C range joins, bounded int8 CPU, CIB5 entry, registry inventory and select profiles

Development checkpoint, not Stable. Parent `b479ecfcf750ef1a3c097e2cb7ef2c54dd93d6cf`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7):

- `dur-genesis` SHA256 `02c521b5d79809cf88af548d545b41ed6126755489b2dc903d7e4fe521ea5267`
- `dur` SHA256 `f86f14a13bb0616618be0b88b8900bd768d420e0d99fefacfb68a8194a2eb7df`
- `dur-next` SHA256 `5bff2bc87040d5f0ce316463c5a7c862720f3b74c25f44b87a17f047de96646a`

C11 Morph: admitted sequential literal ranges with scalar conditionals and
lexically scoped induction names. Authored259+259 vectors,1554 VM,
1036 original native C11 O0/O2 under UBSan,152 native reexports,256 intended
changes,6 exact old wires/2 recovery/9 no-output refusals. Independent
783+783 observations (333 expected changes) on original native C11,
source/wire/recovered VM and C/Rust/Go/Python native reexports; four former
refusals newly admitted, two previously supported mixed cases and six
older examples source/wire exact, 16 no-write negatives. Historical C
1206+1206 (486 intended); previous Go mixed783+783 (333 intended), six exact
mixed and eight older wire/source pairs, 16 no-write. No unexpected differences.

Native quantized CPU signed-int8 row-major matvec: bounded rows1..16/cols1..64,
exact i64 accumulation, checked rational scaling/truncate toward zero,
no silent saturation. 1570+2 native cases, 7886 output scalars,356
overflow refusals; earlier CPU tensor850+3 regression. Native binaries
reproduce prior isolated hashes. Not GPU, ONNX, training or a full LLM.

Native DUR CIB5 typed pure entry (up to four typed immutable parameters),
separate CIA5 canonical full i64/Bool invocation wire. Actual 1,217 cases
including 1,118 terminal invocations (145 exact trapped indices), invalid/
truncated source, malformed args, malformed instructions and scope controls.
Wrong argument mutant detected. Prior CIB4 1,182 fresh regression groups,
both binaries exact, earlier sources unchanged. Not complete self-hosting.

Local DPM registry inventory fixed SHA-named entries: sorted, max 32 objects
and 4 MiB aggregate, verifies internally consistent package, not independent
source of trusted pins or authentication. 8 byte-exact compositions of
previous pinned verify receipts (16 entry checks, slots none/8/9/100), two
empty, ten cap/fuel/flag refusals, 18 invalid entry/count/oversize/symlink
refusals, all strict snapshots unchanged. Actual 33-entry count and individual
oversize tested. Independent aggregate gate constructed 30 genuinely valid
65,000-byte source packages and verified all 90 old/new direct receipts. Both
CLIs admitted 29 entries/4,105,491 bytes and refused 30/4,247,060 bytes with
the specific aggregate limit; no stdout or filesystem changes. Studio inventory UI shows discovered digest only as selectable
text, never injects an independent trusted pin, uses actual compiler and does
not execute. 142 Node+18 packaging tests, two actual bundled GUI runs marker
ok:genesis-registry-inventory.

Sentinel zero/descending u16 conditional profile: actual ARM64 CSET,
CSET+UBFIZ for fixed-shift powers of two, XZR CSEL and descending CSINC or
MOVZ/CSEL, actual x64 branch and exact constant stores. Scoped 13 functions,
1053 actual native x64+VM/math pairs,2106 decoded flags/literal comparisons,
5096 selected bit-mutant refusals; no negative literals or general machine
proof. Actual typed-object ARM64 Mach-O and x64 ELF selected alt, p3 and
zero profiles VERIFIED; six one-bit instruction/immediate changes FAILED,
certified=false. Full 239/239 actual pinned Sentinel tests, no skips.

Compiler302 focused+4 project/lib/bin +14 actual external tests, strict Clippy,
pinned native LLVM object CLI28, Linux preview226. [Machine-readable evidence](evidence/phase52/).
