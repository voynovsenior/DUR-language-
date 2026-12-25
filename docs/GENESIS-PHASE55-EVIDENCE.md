# Genesis phase55 — strict TypeScript Morph, hashed model data, CIB8 graph and tri-bitwise proof

Development checkpoint, not Stable. Parent `05f428b78fecf0346c2f537fb46687c9ed922b62`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7,
Node v24.24.0, official tsc 5.9.3):

- `dur-genesis` SHA256 `9bdbb6e96399c42e2848fc92439523d22d08aaafeacf37a6caded6606535931d`
- `dur` SHA256 `acc26421affa675d32142dc50981d7f88ecc189fc27a10697db7ff2d03dc625c`
- `dur-next` SHA256 `75746d0a093234b0b1e5fcdcc4f42599d2389d46abc070ac6d30a7c58a8973a2`

DUR Morph adds a genuine editable .mts TypeScript ESM module for the supported
typed IR8 scalar/Bool profile. Explicit bigint/boolean signatures, strict
`tsc --strict --noEmitOnError` compilation and declarations, runtime arity/
value guards and named traps. Export-only; no TypeScript source/metadata
import, no direct host entry wrapper (import the compiled module).
Authored actual pinned TypeScript 5.9.3 and Node: two strict module/consumer
compiles with declaration generation, eight real compile-fail/no-emit cases,
5,730 compiled Node executions and5,730 VM,90 intended changes,19 old
IR wires114 old six-target outputs exact, four unsupported imports.
Independent3,805+3,805 observations,315 expected changes, two standalone
declaration consumers compiled/ran,16 compile-fail no-emits,20 runtime
boundary refusals,19 old wires114 past outputs exact and capability only new
TS export. Previous C++4,566+4,566/378 expected,20 compile failures and
exact two prior C++ test programs. Zero unexpected. Official tsc tar
SHA256 10e108c9cf7d5f2879053dff18515fb405abf2ccef63eaaf017d9c571687a1d3,
launcher plus implementation pin and actual version confirmed.

DUR native DURQ1 bounded data-only canonical model envelope 60–1578 bytes,
dimensions, activation modes, weights, biases and rational scales explicit.
Caller supplies independently trusted SHA-256 pin; model contains no
executable code. Strict parse, SHA check then actual offline inference via
previous two-layer CPU API; canonical DURR1 i64 or int8 outputs, no writes.
Native1834+3 (7712 scalars,577 pin refusals,24 overflow), previous two-layer
1396+2 and 720 actual separate native stage comparisons, previous native
binary hashes exact. No full model architecture, GPU, ONNX or LLM claim.

Native CIB8/CIA8 typed acyclic three-helper graph: explicit typed root
bindings and source/result mappings, verifies all helper programs and
arity/types before executing, rejects forward/self references and repeated
targets, precise stage-local first trap. Native3844 groups (3600 terminal,
2253 i64,536 Bool,458 stage0 traps,219 stage1,134 stage2;54 exact graph
compilations and190 malformed/scope), wrong-slot mutant caught. Fresh prior
CIB7 5204 exact native regression. Not unrestricted function graph or full
self-hosting.

Sentinel independently decodes actual eight admitted three-input bitwise
LLVM instruction patterns (including mask select and majority); eight-row
truth table per bit, all 64 bits independent within admitted model.
Actual5832 native x64+VM/math triples,128 semantic rows,2296 selected
mutation refusals, wrong template safeguard. Actual ARM64/x64 matching
selected receipts VERIFIED and one-bit mutants FAILED, certified=false.
Full249/249 actual pinned solver/LLVM, no skip; no physical ARM execution
or entire-program certification.

Studio147 Node+18 packaging tests, two actual bundled Electron full runs
with newest ok:genesis-typed-typescript-morph marker. Real strict tsc
compiled consumer returned 42n and matched overflow trap. No TS import
or automatic execution. Phase50 real native Studio DMG/EXE dev-preview
already verified; not publisher signed or Stable.

305 focused compiler tests +4 project/lib/bin +17 actual external,
strict Clippy, pinned native LLVM object CLI28, Linux preview226.
[Machine-readable evidence](evidence/phase55/).
