# Genesis phase54 — C++17 export, bitwise truth-table proof, two-layer CPU and CIB7 composition

Development checkpoint, not Stable. Parent `d1a2dbcfa21e148885e4100107aa41d1c455a986`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7,
Node v24.24.0, g++ 14.2.0):

- `dur-genesis` SHA256 `2ed4e80a6158694046c5c5fa06f0fc1dee011228901e9dcafdb0e0eb30ed8e6e`
- `dur` SHA256 `0fa626a913b98fcc812626cfc330f050a0c3941a64052b1cbee8e308e3877f7c`
- `dur-next` SHA256 `0e3f770ab7aeaa1e5781e7df99a7bede2e3a66e38f89acb1736683342a6088e2`

DUR Morph adds editable C++17 for supported typed IR8 scalar/Bool, checked
arithmetic and exact portable signed/unsigned bit reconstruction without
signed UB or `__int128`. Public exact type/arity boundary uses deleted
mismatch; no implicit narrowing/coercing entry overload. Separate typed
trap categories. No C++ import or legacy export claim. Authored 2,865
inputs/variant, 11,460 actual g++ native executions O0/O2 UBSan and 5,730 VM,
90 intended changes, 428 overflow,90 div0,404 invalid shift;19 previous wire
and95 five-language emission bytes exact, four unsupported imports refused.
Independent4,566+4,566 observations (378 expected), real C++17 pedantic O0/O2
UBSan, source/wire/recovered/new and original reference VM;20 strict
compile-fail,16 deterministic alias/source/wire/bothCLI,8 no-write imports,
2 no-clobber and2 old target refusals. Historical JavaScript3,805+3,805
(315 intended), exact old wires/95 exports and capability change only cpp.
Zero unexpected differences; finite tests not a whole-program proof.

DUR native quantized CPU two-layer composition: explicit dimensions
input1..64, hidden1..16, output1..16; independent per-layer i64 bias,
rational scales, explicit ReLU flags, exact signed int8 hidden clamp,
final i64 or int8, checked arithmetic and no partial output. Native
1396+2 (4816 output scalars,592 overflow refusals), plus720 actual
comparisons using separate native hidden/final calls. Previous bias
3342+3 exact native regression. No trained model, GPU or LLM claim.

Native DUR CIB7/CIA7 typed acyclic two-helper composition, both CIB5
helpers validated, exact unary outer argument/result type and canonical
typed inner forwarding, first trap prevents second. 5,204 groups,5,041
terminal outcomes (1,405 i64,1,556 Bool,2,008 first-stage traps,72
second-stage traps),30 source bundle builds,133 malformed/scope controls.
Wrong order mutant detected; fresh prior CIB6 8,001 and both native hashes
bit-identical. Not full self-hosting or unrestricted call graph.

Sentinel independently checks seven scoped actual LLVM bitwise composition
patterns with two inputs; 56 explicit per-bit truth-table rows, all 64
bits independent in the admitted model. 1,183 actual Linux x64+VM/math pairs
and 1,664 bit mutations refused; deliberately false expected-template mapping
with corresponding wrong machine bytes still rejected by independent truth
table. Actual ARM64 Mach-O and x64 ELF verified matching selected receipts and
refused mutations, certified=false. Full 244/244 Sentinel tests no skips.
No physical ARM execution or entire-program certification claim.

Studio 145 Node +18 packaging, actual two complete bundled Electron GUI
runs newest ok:genesis-typed-cpp-morph marker, typed-only C++ export, stale
output and legacy refusal, real Linux g++ fixture42 and overflow trap.
JavaScript remains supported, C++ imports refused. Native Stage50 Studio
DMG and EXE both real installed CI success (ad-hoc/unsigned dev-preview).

304 focused tests +4 project/lib/bin +16 actual external tests, strict Clippy,
pinned native LLVM object CLI28, Linux preview226.
[Machine-readable evidence](evidence/phase54/).
