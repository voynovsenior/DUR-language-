# L4 complete bounded module equivalence (Phase68)

The independent module equivalence command compares two actual pinned-compiler
admitted pure canonical IR8 modules (source or wire). It is not a new
compiler transformation: it checks the before/after results. The modules
must have exactly the same sorted function inventory and scalar signatures;
renaming, helper insertion/removal, ABI adaptation and unknown IR constructs
are rejected rather than silently ignored. Every function, even unreachable
from either main, requires an explicit domain specification in one manifest.

```json
{
  "profile":"dur3-module-equivalence-manifest-v1",
  "functions":{
    "twice":{"profile":"dur3-explicit-preconditions-v1",
             "preconditions":[{"min":"-100","max":"100"}]},
    "main":{"profile":"dur3-nullary-equivalence-v1","preconditions":[]}
  }
}
```

Argument-bearing functions use existing v1 interval/Bool or v2 relational
nonvacuous preconditions. Nullary functions use the explicit empty-input
domain profile; its assumptions are true on the single empty tuple.
Both modules independently satisfy the existing whole pure module parser:
at most eight non-main functions plus main, four scalar arguments,
128 ops/function, eight branch levels/function, eight active call frames,
1024 syntactically expanded ops/entry and 4096 total across entries *per
module*. All calls, immutable eager locals and selected branches are
expanded separately. No callee domain is assumed when checking a caller.
No recursion, memory, effects, mutation at the admitted IR level, indirect
calls or unsupported controls are admitted. Source assignments and bounded
range loops already lowered to immutable canonical IR may be compared;
this is not a proof of source lowering.

Each function's actual pinned Z3 query checks satisfiable assumptions then
asks whether the two original functions differ in returned scalar or first
arithmetic trap category. A SAT model must satisfy the actual domain and
distinguish the two independently concretely executed outcomes; both are
then replayed against the original pinned canonical DUR VM, not a normalized
or regenerated program. A mismatching or missing witness is UNKNOWN.

The report binds both source/IR identities, exact raw/canonical manifest
identities, all function signatures/domain hashes and query hashes, actual
solver identity and every result. It tracks coverage as verified/failed/
unknown/unsupported/not_run and separate syntactic expansion totals for
both modules. VERIFIED requires every function verified; a checked
counterexample makes aggregate FAILED. With no checked failure, UNKNOWN
takes priority over UNSUPPORTED. Missing authority or inventory never
increments verified coverage. Each function has the existing worker bound
and a 1..5000 ms solver timeout.

```sh
python3 tools/genesis/sentinel/sentinel_module_equivalence.py before.dur after.dur \
  --manifest equivalence.json --compiler /path/to/dur-genesis \
  --compiler-sha256 <explicit-pin> --z3-library /path/to/pinned/libz3.so.4
```

Real tests compare a canonical three-iteration range-loop/call/SSA module
returning 42 against an explicit optimized constant-main module, and a
mutant returning 48. A selected branch inversion is proved with preserved
checked arithmetic; a sign-swapped branch mutant is actually detected.
The new signed scalar literal match from Phase67 is compared against a
handwritten nested conditional tree with MIN, -1, 0 and default branches,
including the selected divide-by-zero trap; a mutant replacing the 0-arm
trap with a value yields an original VM witness n=0. Other tests show
that a helper's restricted equivalence domain cannot justify calls outside
it: overflow vs return and overflow vs division-by-zero are detected in
nullary main. Inventory/signature/manifest/pins and dual VM witness gates
are fail-closed. Actual source/wire query parity is checked.

This is conditional solver-relative L4 inventory equivalence evidence, not
a whole-program proof, source transformation correctness proof,
native/machine validation, trace/fuel equivalence or certificate. The
existing module contract/selected-function receipt modes remain unchanged;
this profile has no receipt replay CLI in this patch.
