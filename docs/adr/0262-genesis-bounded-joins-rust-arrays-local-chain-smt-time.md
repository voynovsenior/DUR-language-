# ADR 0262 — bounded joins, Rust arrays, local chain, solver and VM time

Experimental typed profile. One nonterminal root if/else per scalar
function may contain only assignments to initialized pre-join mutable
scalar locals or an empty arm. Validate the original full type/ownership
frontend and supported grammar, generate selected scalar continuation
helper functions with collision-checked names and bounded captures,
then use existing linear mutation lowering and ordinary concrete IR8
validation. Common continuation is duplicated syntactically, never
executed twice. Condition evaluated once, only chosen helper runs,
selected assignment and subsequent continuation keep eager first
fault order. No nested joins, early return, loop, reference or mixed
aggregates/generics. Bounded captures16, arm/prefix/tail32, joins8
per module and total functions128 plus existing IR limits. Generated
helper calls add resource/fuel overhead; no claim of source-level fuel
identity. Previously admitted program IR bytes preserved.

Rust source-only explicit immutable fixed i64 or bool array root literal
1..64 exact elements, direct nonnegative canonical literal index in bounds,
scalar read, known i64 witness if actual initializer provable. Preserve
eager order and existing scopes; no repeat syntax, alias/mutation/array
ABI/dynamic index or new wire.

DURchain local typed data-state reference bridge uses the existing
pure IR8 VM and checked Shield gas bound. State/batch/contract exact
independently supplied SHA pins, canonical fixed-endian encoding and
domain-separated hash chain, ordered inputs and atomic all-or-nothing
state result; no public network, money, keys, consensus, general storage
or OS sandbox. Details in GENESIS-LOCAL-DATA-CHAIN.md.

Sentinel adds separately bounded selected pure i64 QF_BV leaves, exact
checked signed 64-bit semantics and first arithmetic trap category,
using explicitly trusted pinned local Linux x86-64 Z3 4.13.3.0.
Solver-relative UNSAT is not a proof certificate; SAT only reported
as checked counterexample when concrete independent evaluator and actual
trusted DUR VM both agree. Missing solver/platform/pin/timeout/malformed
input returns UNKNOWN, no arbitrary SMT or code execution. No entire
source program or linked machine proof. Local installed library digest
and version verified; no solver binary distributed, and no assertion
of freshly authenticated vendor archive.

Studio Time Machine is read-only playback of explicit actual bounded
typed VM execution trace: before/after events, function PC, stack and
slots, call depth, fuel, returned/trapped status and truncated prefix.
Navigation never executes again or invents state; clear if editor changes
or panel closes. No native debugger, instruction-level source location
or reverse execution outside the recorded history.
