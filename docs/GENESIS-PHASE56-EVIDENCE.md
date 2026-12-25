# Genesis phase56 — checked Java export, reusable Trinity, pinned batch and checked arithmetic proof

Development checkpoint, not Stable. Parent `ec2e6c65731ba794724bc32c194c3a6e4862d8c2`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7,
Node v24.24.0, local pinned Debian Java/javac module 21.0.13.1):

- `dur-genesis` SHA256 `0be2ff25caef2d7e8bc3dcbe0f36b31a18ecc818c8d02e8a811c3ae4ac9c3cce`
- `dur` SHA256 `ce7d29e8a3fd2b9af5513ff2a9eb79c3df362d8dd2caaaefc20f2ca2b4ed0c44`
- `dur-next` SHA256 `987c487356a313e0f884d00f840f1d57fe730ce6544c316092413d893a50888f`

Java Morph export-only, fixed `DurProgram.java` public class, strict
Long/Boolean public wrappers and checked primitive long arithmetic internally.
Actual native javac module with strict compiler warnings, default JVM and
-Xint: authored 11,460 JVM observations and5,730 VM,90 intended changes;
eight compile-fail cases,19 prior wires and133 previous seven-target
emission bytes exact,4 unsupported imports refused. Independent actual
4,566+4,566/378 intended,20 strict compile-fail plus2 null refusals,
8 deterministic equality,19 old wires and133 prior outputs, no-write
import/no-clobber. Historical TypeScript3,805+3,805/315 expected,19 old wires
and133 exports exact; strict actual tsc and compiled Node. Zero unexpected.
CI Java gate explicitly allows independently observed real Java21 host
hashes (records binary/modules/libjvm/release), not a claim of the same
local Debian pin. This alternate branch also actually rerun on local Java21.

Trinity reusable explicit-vector JS comparison driver: pinned compiler and
Node binary snapshots, private work directory, POSIX bounded child and pipes,
actual source or canonical IR, 1..64 user-defined typed i64/Bool vectors;
returns distinct MATCHED_TESTS/FAILED/UNSUPPORTED, no mathematical proof or
OS sandbox claim. Actual source9/9 and canonical IR9/9 (including >2^53,
overflow, invalid shift, div0, lazy selection), test-only mutation caught
one row (VM0 vs Node1), six malformed vectors, invalid source, missing
function, symlink, wrong compiler/Node pins never executed, output/deadline
refusals; all source snapshots unchanged. [Driver documentation](GENESIS-TRINITY-VECTORS.md).

DUR native independently pinned DURQ1 model batch DURI2 up to16 rows, one
pin check/parse, ordered native per-row two-layer inference, canonical DURB1
results, first failure refuses entire batch (no partial output). Exact876+3
(47,968 output scalars),1164 actual separate single-row comparisons, prior
single1834+3 exact native. No trained model, GPU or LLM claim.

Native DUR CIF8 graph execution fuel cap (canonical 0..240 budget), charge
only actual executed instructions, precise pre-instruction exhaustion stage/PC,
first trap order. Native796 groups (634 exhaustion,27 traps,84 successes,
37 unmetered exact comparisons,14 malformed/priority/scope), off-by-one
mutant caught; prior CIB8 3844 native source/wire/results fresh match.
No OS CPU time or allocator memory guarantee.

Sentinel exact scoped ordered checked compositions (a+b)+c, (a+b)-c,
(a-b)+c, (a-b)-c; decoded ARM64 ADDS/SUBS and B.VS/B.VC, x64 ADD/SUB and
JO/JNO. Exactly three ordered paths. 2,916 actual native x64+VM/math pairs
(1720 success,720 first overflow,476 second overflow), precise VM trap
PCs and no-store native canary,1,856 selected bit-mutant refusals,
four pinned Z3 widened 65-bit overflow/path UNSAT checks. Actual emitted
ARM64/x64 matching receipts VERIFIED, first branch mutants FAILED,
certified=false. Full 256/256 Sentinel tests no skips; no physical ARM
execution / blanket certification claim.

Actual reproducible comparative benchmark: two total typed-IR8 i64 bitwise
kernels, Linux x86_64, same separate C ABI driver, 2 million calls x5,
-O2, no LTO, shared-host measurement not overall language ranking. Verified
all checksums against independent word oracle. Phase56 majority median ns:
DUR IR8+LLVM 4.882 / C++17 4.530 / Rust 4.903; mask 5.101 / 5.155 / 4.958.
Results include raw times, compile/link latency, native command RSS,
object/executable size and previous Phase55 baseline. No personal M5 claim.
[Phase56 measurement](benchmarks/typed-tri-phase56-linux-x64.json);
[Phase55 measurement](benchmarks/typed-tri-phase55-linux-x64.json);
[reproducible script](../tools/genesis/bench/typed_tri_compare.py).

Studio149 Node+18 packaging, actual two complete bundled Electron GUI runs
with newest ok:genesis-typed-java-morph, explicit legacy denial, real
javac/JVM fixture42 and overflow trap; no Java import or automatic run.
Native Stage50 Studio DMG/EXE dev-preview both earlier installed CI success.
306 focused compiler tests +4 project/lib/bin +18 actual external, strict
Clippy, pinned native LLVM object CLI28, Linux preview226.
[Machine-readable evidence](evidence/phase56/).
