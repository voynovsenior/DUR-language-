# Genesis phase53 — JavaScript BigInt, quantized bias, CIB6 helper calls and Live Morph

Development checkpoint, not Stable. Parent `be11a1a71aa388b2d945ce0af2d17dcd4ef0f993`.
Exact local Linux x86_64 binaries (Rust 1.100.1, Go 1.27.5, LLVM 19.1.7, Node v24.24.0):

- `dur-genesis` SHA256 `84717e675813b471f8db0e99c08f37167bb679cb9ffa20da5337e28907863d97`
- `dur` SHA256 `d521212b917591473ef5b98b30cc764fa08d92efd3ef254d9593ac56654a4f35`
- `dur-next` SHA256 `a270b50098b7cd4e51ec649b5f10d6030483fb25865d6badedc3f31ed2de2c5c`

DUR Morph adds a genuine editable Node ESM JavaScript export for supported
typed IR8 scalar/Bool, BigInt checked signed i64, explicit boundary guards,
lazy branches and stable named trap categories. No JS Number integer
conversion, arbitrary JS import, or legacy export claim. Authored finite
qualification 2,865 inputs/variant, 5,730 real Node and 5,730 VM observations,
90 intended mutant changes, matching 428 overflow, 90 division by zero and
404 invalid shift; 18 legacy wires and 72 older C/Rust/Go/Python emission bytes
exact. Independent 3,805 control +3,805 mutant observations,315 expected
changes,20 strict boundary refusals,16 deterministic alias/both-CLI/source/wire
equal exports,8 JS import no-write refusals,2 old-target and2 no-clobber
controls;18 old wires and72 old emissions exact. Typed capability adds only
javascript; legacy capability bytes unchanged. Historical C mixed783+783
with333 intended changes, previous mixed and source wires exact.
No unexpected discrepancies. Finite tests, not mathematical proof.

DUR native int8 CPU quantized bias/ReLU/clamp: explicit signed i64 bias,
checked dot+bias and scaled intermediate, deterministic truncation toward
zero; optional ReLU and separately named signed int8 clamp output. 3342+3
native checks (12,776 actual output scalars, four modes 553 each and 1112
overflow refusals). Prior1570+2 matvec regression; both native binary hashes
exact previous preflight. No GPU or LLM claim.

DUR native CIB6/CIA6: bounded pure typed helper calls, independently admitted
CIB5 helper files with exact return/arity/type mapping and canonical argument
forwarding. 8,001 groups, 7,794 terminal invocations (2,766 i64,3,816 bool,
1,212 precise overflow), 64 compiled bundles and 143 refusal/authority cases.
Wrong callee mutant caught. Fresh previous CIB5/CIA5 1,217 cases, 19 compiled
sources and exact native binaries. Not general recursive call graph or full
self-hosting.

Sentinel full239/239 actual pinned local solver/LLVM; previous IR and pinned
machine fixtures unchanged. No general machine-code certification.

Studio genuine typed JavaScript Live Morph: actual Node ESM export42,
overflow trap, no stale output on invalid source, explicit legacy JS refusal.
143 Node+18 packaging tests, two actual bundled Electron UI runs with
ok:genesis-typed-javascript-morph marker. JS source import still unsupported.
Actual native Studio DMG/EXE Phase50 CI installed and executed, newer native
installers pending. No publisher signing or Stable claim.

303 focused compiler tests +4 project/lib/bin +15 actual external tests,
strict Clippy, pinned native LLVM object CLI28, Linux preview226.
[Machine-readable evidence](evidence/phase53/).
