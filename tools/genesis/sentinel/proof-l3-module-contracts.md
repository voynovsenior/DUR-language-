# Per-function L3 coverage of a complete bounded pure module (Phase65)

The new independent command checks an explicit manifest that names exactly
every function in the canonical IR8 module, including nontrivial nullary main
and functions not reachable from main. All function rows, type signatures,
terminal branch intervals, immutable root bindings and call indices are
independently admitted. Every call graph entry is checked for cycles and
expansion bounds, not only one selected entry. There are at most eight
non-main functions plus main, four scalar parameters per function, 128 ops
per function, eight branch levels per function, eight active call frames,
1024 syntactically expanded ops per entry and 4096 total across entries.
Calls to main remain forbidden. No loops, mutable IR slots, indirect calls,
memory, FFI, or effects are admitted.

Manifest example for `int inc(int x){return x+1;} int main(){return inc(41);}`:

```json
{
  "profile": "dur3-module-contract-manifest-v1",
  "functions": {
    "inc": {
      "profile": "dur3-explicit-preconditions-v1",
      "preconditions": [{"min":"0","max":"100"}],
      "postcondition": {"min":"1","max":"101"}
    },
    "main": {
      "profile": "dur3-nullary-contract-v1",
      "preconditions": [],
      "postcondition": {"min":"42","max":"42"}
    }
  }
}
```

The existing v1 interval/Bool and v2 relational contracts apply to functions
with arguments. Each nullary function requires the separate explicit
postcondition profile; its single input is the empty tuple, with SAT
precondition true. The entire inventory must be present in the manifest;
missing/extra/duplicate names fail closed. Canonical and raw manifest
digests, input/IR SHA, compiler pin and each function's canonical contract,
query SHA, constructive witness and actual solver identity are reported.
Each function's proof is independent, fully expanding all called bodies
without using their contracts as axioms; a callee verified under its own
precondition does not justify a caller invoking it with unsuitable values.
The symbolic interpreter preserves eager first trap ordering as in prior
profiles. SAT witnesses (including nullary empty model) must satisfy the
domain, violate the postcondition/no-trap property in the concrete
interpreter, and reproduce in the original pinned canonical DUR VM.

Command:

```sh
python3 tools/genesis/sentinel/sentinel_module_contract.py project.dur \
  --manifest module-contracts.json --compiler /path/to/dur-genesis \
  --compiler-sha256 <explicit-pin> --z3-library /path/to/pinned/libz3.so.4
```

Reports show actual sorted function inventory, per-function row/status,
expanded operations, and aggregate counts. VERIFIED requires every function
to be VERIFIED; a checked counterexample is FAILED even if another function
is inconclusive. Without checked failure, UNKNOWN takes priority over
UNSUPPORTED; unsupported input/manifest cannot claim coverage. Missing
authority or manifest leaves functions not_run, never increments VERIFIED.
Each query has the existing SMT/worker limits and a per-function timeout
of 1..5000 ms; module expansion is capped separately. Compiler and solver
files are pinned and snapshotted. Z3 version is only reported as observed
after a validated worker result.

Tests include real four-function pure module with a nontrivial main returning
42, source/IR query parity, relative relational order contract, a failed
unreachable helper despite successful main, failed nullary main, and an
overflowing call to a separately verified callee outside its own precondition.
Missing manifest entries, forged solver receipt, contradictory per-function
preconditions and invalid pins cannot masquerade as full coverage. Existing
standalone selected-function profiles preserve their prior strict inventory
and exact query format.

This is complete *inventory coverage* of the admitted bounded pure module
under explicit per-function domains; it is not proof of callsite precondition
adherence, arbitrary whole-program properties, source lowering, memory/native
behavior, trace/fuel, general termination, or a certified build. No proof
certificate is emitted. Ordinary test success remains distinct from
solver-relative UNSAT evidence.
