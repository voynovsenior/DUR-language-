# Genesis phase57 — editable WebAssembly WAT, native Trinity, graph Time Machine, autodiff and checked multiply proof

Development checkpoint, not Stable. Parent `fc15f20bccbb0c0e1c88bbc1915cf49ac717eff8`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7,
Node v24.24.0, official WABT 1.0.39):

- `dur-genesis` SHA256 `a5069be971f74cbdc5cc0db73613457158d704dd5cb31bb6de98687afb148d43`
- `dur` SHA256 `281114d85941b768b5607a795f2fec5399cdbde6c1618b74c6d7adadd5e345f1`
- `dur-next` SHA256 `1a5edc55b2e1bfd72cacb2ded47ceab4d7570a883d47d065d350865c829ead8d`

DUR Morph adds a genuine editable WebAssembly WAT text export for supported
typed IR8 scalar/Bool. Pure wasm module, no imports/memory, checked signed
i64 and canonical i32 Bool, explicit trap-status/reset contract. Raw host Wasm
conversion is not protected before ABI entry; noncanonical Bool within i32
is refused. No binary export or import claim. Authored actual WABT1.0.39
binary assembly and Node WebAssembly engine,4,021 vectors/variant,8,042
actual wasm executions and8,042 VM,90 intended changes,798 overflow/90
div0/404 invalid shift;4 invalid Bool traps, all shift counts0..63 and near
sqrt(MAX) multiplication,19 prior wires and152 eight prior exporter bytes
exact. Independent 3,805+3,805/315 expected, two actual compiled/validated wasm,
six raw Bool ABI refusals with code4/reset, four explicit host conversion
scope checks,16 deterministic alias/bothCLI/source/wire,19 old wires and152
old exports exact;8 no-write imports,2 no-clobber,2 old-target refusals.
Previous actual Java historical4566+4566 (378 intended), all 19 old wires and152 previous exports exact. Zero unexpected. Official pinned WABT tar SHA256
a10d4f4b15b91de8ab2ccb4700ef12185736f0bc96ee809e83b17f7ea743fd2.

Native Rust Trinity finite vector CLI: actual `dur typed trinity INPUT --to
javascript --vectors FILE --node ABSOLUTE --node-sha256 HEX` with bounded
canonical DURVECTORS 1, exact caller-pinned Node, in-process typed IR VM
and real generated JS ESM. Private scratch, no arbitrary foreign script,
bounded subprocess/diagnostic/reader deadline, typed traps and outcomes,
source unchanged. POSIX only, no OS sandbox, finite comparison not proof.
Actual both CLI36 source/wire observations,128 maximum-vector observations,
20 invalid no-write,2 wrong pins never executed,2 symlink and2 --out refusal.
Rust native mutation test actual XOR→OR caused FAILED (VM0 vs Node1);
direct timeout, too much output and inherited-pipe deadline controls.
[Documentation](GENESIS-TRINITY-NATIVE-JS.md).

Native DUR graph Time Machine: actual charged-instruction snapshots global fuel,
stage/target/PC/op/arg/live typed stack/locals/graph slots and uncharged
successful-stage result snapshots; reverse recorded events, no false re-execution
or event for budget-blocked/unselected/unreachable instruction. 769 paired
trace/meter cases (658 exhaustion,27 traps,84 successes),7 invalid+8 scope,
784 groups;7,944 charged+926 result snapshots each direction. Wrong reverse
order mutant caught. Fresh previous CIF8 796, native hashes exact.

Native DUR exact bounded integer polynomial autodiff DUAD1 (1..16 acyclic
nodes, scalar input, constants,+,-,*, complete tape validation, checked value
and derivative/product-rule terms). Native1783+2 independent sparse
polynomial/analytic derivative oracle,1299 results (999 nonzero derivatives),
467 overflow,12 tape and5 malformed frames. Previous pinned batch876+3
and1164 actual row comparisons exact native. Not automatic differentiation
of arbitrary rounded functions, general model training or GPU inference.

Sentinel exact scoped checked multiply/arith compositions (a*b)+c,
(a*b)-c,(a*b)*c,(a+b)*c,(a-b)*c. Actual decoded low/high paired ARM64 product
and compare against sign extension, x64 IMUL and exact OF branch, three
ordered paths, both overflow statuses no-store. Actual6655 native x64+VM/math
triples (3824 success,1518 first overflow,1313 second overflow),2752 bit
mutation refusals,4 wrong-polarity and1 mismatched-high-product refusal.
Five pinned Z3 UNSAT queries for the abstract arbitrary 128-bit product
representability guard and widened add/sub, not direct multiplier proof;
initial multiplier solver timeout explicitly documented. Actual two target
objects matching selected receipts VERIFIED, mutants FAILED, certified=false.
Full 263/263 Sentinel tests no skips; no physical ARM run or blanket
machine/program cert.

Studio151 Node+18 packaging, actual two complete bundled Electron GUI runs
newest ok:genesis-typed-wat-morph marker, typed-only WAT text, explicit
legacy refusal and stale clearing; actual WABT+Node test42/traps.
No automatic execution or WAT import/.wasm binary export UI.

Phase52 dedicated remote CI detected a historical fixture regression in
its *test harness*: older Phase51 correctly refused newly admitted multiple
C loops. Forward corrected strict comparison and CI-only branch
bba14f69f645568574d6e8fb2b63d90fde91c32e keep exact compiler source and
original historical pin, re-run 65 additional real fixture observations
and 1017+1017 prior observations, zero unexpected. Generalized historical
export comparison now explicitly requires one named append to the exact
previous export capability array, preserves all other bytes and all old
exports (no known-target fallback). Primary promotion
requires qualified exact CI; no concealed failed run.

307 focused compiler tests +4 project/lib/bin +3 native Trinity unit tests +20 actual external tests,
strict Clippy, pinned native LLVM object CLI28, Linux preview226.
[Machine-readable evidence](evidence/phase57/).
