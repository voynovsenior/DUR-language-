# ADR 0116: shared read-only arguments across an atomic D3B1 batch

`dur run-dur3-batch-args-v1 INPUT.d3b STATE_IN.d3s ARGS_IN.d3s NEW_STATE.d3s`
combines the existing D3B1 batch (ADR 0082) and the existing read-only
argument convention (ADR 0111). It does not add a bytecode, state or batch
format. The two canonical D3S1 input counts must sum to the common exact
arity of every embedded DUR3 program. Either count may be zero. The
persistent prefix is followed by one immutable argument vector shared by
all steps. A caller chooses this boundary; D3B1 does not encode it.

After verifying the batch's framing, declared limits, and embedded
programs, the runner checks store targets in **every step before executing
any step**. It rejects the first suffix store in increasing step number
then increasing instruction number, even an identity store, a store on an
untaken branch, or a store in a later step that a prior trap would prevent
from running. Such a request fails with no outcome and no output. The
error reports the zero-based step number and the offending concatenated
slot, instruction and **embedded-program-relative** byte offset:

```text
DUR: D3B1 step 1: read-only DUR3 argument slot 1 written at instruction 1, byte 13
```

Upon admission, each step sees staged persistent values from the preceding
step and exactly the original arguments. The batch charges only existing
instructions under each step's declared budget, never transfers unused
fuel, and has no override for declared budgets. A successful batch
publishes only the persistent prefix, with the final step's return value.
On any trap all staged persistent writes, including earlier steps, are
discarded. Both input files are unchanged on success and failure.
Publication keeps the current hard-link/no-overwrite contract.

The profile is `dur3-batch-args-v1`; outcomes use the same fields, field
order and integer/decimal-string conventions as `dur3-batch-v1`:

```json
{"profile":"dur3-batch-args-v1","outcome":"committed","steps":2,"value":"44","fuel_used":12}
{"profile":"dur3-batch-args-v1","outcome":"rolled_back","step":1,"trap":1,"pc":5,"offset":41,"fuel_used":11}
```

The suffix is nonpersistent, not confidential; code can deliberately copy
its values into durable state or return them. Prior single and batch APIs,
wire artifacts and meter semantics are unchanged. This check is not
authentication, distributed agreement, or stable release evidence by itself.
