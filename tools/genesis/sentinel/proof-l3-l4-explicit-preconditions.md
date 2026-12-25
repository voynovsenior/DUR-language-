# Sentinel L3/L4 — explicit conditional contracts (experimental)

Separate profile `dur3-sentinel-conditional-report-v1`; existing L4 profiles
and receipt semantics are unchanged. Two modes:

* L3 `contract`: for all inputs satisfying the explicit precondition,
  the selected pure function returns without arithmetic trap and its
  returned value satisfies the explicit postcondition.
* L4 `equiv`: for all inputs satisfying the same explicit precondition,
  the two selected functions return the same typed value or trap with
  the same first arithmetic trap category. Trap identity is category,
  not source PC, fuel or trace.

The independent existing canonical IR8 bounded scalar tree parser and
encoder is reused, admitting pure i64/Bool expressions and bounded
terminal branches, plus branchless leaves. Its original function,
arity, operation, depth, inventory and type restrictions apply
(no locals, calls, effects, arbitrary CFG, recursion or unbounded loops).
The selected function must have at least one substantive argument
constraint; zero-argument functions are not in this conditional profile.

## Explicit contract format

Both modes require a small JSON spec, up to 8192 bytes. L4 example:

    {
      "profile": "dur3-explicit-preconditions-v1",
      "preconditions": [
        {"min": "-100", "max": "100"},
        {"min": "-100", "max": "100"}
      ]
    }

Preconditions are **positional** (argument order) and conjunctive.
An i64 interval uses canonical decimal strings (not JSON numbers);
bounds are inclusive, within signed i64, and min <= max.
Bool constraints use `{"equals": true}` or false. A null entry
means unconstrained. At least one interval must be smaller than the
full i64 range or a Bool must be fixed. Duplicate keys, missing or
unknown fields, malformed, contradictory or entirely unconstrained
specs fail closed. L3 additionally requires a `postcondition`
using the same interval/exact-Bool format for the return type,
not null; a full i64 range can expressly mean "no trap".

Example L4: for

    int f(int a,int b){return (a+b)-b;}

and

    int f(int a,int b){return a;}

(with trivial main in each input), under bounds [-100,100] for
both arguments, the cancellation is equivalent. Under a=MAX,
b=1, it is not equivalent: original expression overflows on
the first addition while transformed expression returns MAX.
The exact counterexample is checked against the precondition
and both original VM inputs. This is not a license to optimize
the function without a proven calling precondition.

Example L3: for the original cancellation above, add
`"postcondition":{"min":"-100","max":"100"}` to the same spec.
It proves no trap and expected range only under the explicit
preconditions. Return postconditions do not assert values on
trap: trap itself is a contract violation.

## Reproducible CLI

    python3 tools/genesis/sentinel/sentinel_typed_precondition.py \
      equiv before.dur after.dur --spec pre.json --function f \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

    python3 tools/genesis/sentinel/sentinel_typed_precondition.py \
      contract before.dur --spec contract.json --function f \
      --compiler /trusted/dur-genesis --compiler-sha256 EXACT_SHA256 \
      --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4

Inputs may be canonical .durir snapshots or .dur source.
One explicit compiler SHA-256 required before it can execute;
pinned actual compiler admits each source/wire and regenerates
canonical IR, with exact identity in report. This is not
independent source-lowering correctness. Explicit pinned Z3
4.13.3.0 library is copied from exact checked bytes. Worker
independently reconstructs bounded QF_BV query from typed inputs
and canonical spec, with resource and timeout bounds; no
caller-supplied arbitrary SMT script. First check satisfiability
of precondition alone (constructive independent witness also
provided); then check precondition AND a property violation.
SAT model must be well typed and satisfy every declared
precondition. Independent concrete interpreter and original
pinned VM must reproduce the violation; otherwise UNKNOWN.
Raw spec SHA, canonical spec SHA, both IR/source hashes as
applicable, compiler/solver hashes, query hash and solver version
bind the proof identity. Decimal i64 witness/result values remain
strings in JSON.

Statuses and CLI exits:
* VERIFIED / 0: sat precondition and unsat violation, relative
  to admitted QF_BV model and pinned solver.
* FAILED / 3: sat in-precondition witness, actual original VM
  independently reproduces contract failure or differing outcome.
* UNKNOWN / 2: unconfirmed authority, missing/invalid solver,
  timeout, malformed solver receipt/model, unconfirmed admission,
  wrong witness, or inconclusive solver.
* UNSUPPORTED / 2: malformed or out-of-profile explicit contract,
  unsupported IR/signature.
Both verified and failed reports always carry
`certified:false, certificate:null`. No general L3/L4 proof,
caller-site proof of preconditions, contract inference, loop invariant
proof, L2 memory, L5 native, effects, trace/fuel, full program proof or
arbitrary source correctness is implied. The checker does not alter
the compiled program or automatically insert runtime guards.
