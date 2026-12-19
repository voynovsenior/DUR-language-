# ADR 0082: D3B1 atomic batches of verified DUR3 contracts

Status: bounded development ABI `dur3-batch-v1`; DUR3, its fuel tariff,
and the existing D3S1 snapshot stay unchanged.

D3B1 is the ASCII prefix `D3B1`, a little-endian u32 step count (1–16),
and exactly that many records. Each record is a little-endian u32 fuel
budget, a little-endian u32 program byte length, then exactly that many
DUR3 program bytes. There is no padding, alignment, or trailer.
Total batch size is at most 262,144 bytes; each embedded program keeps
the DUR3 byte/verification bounds. Each budget is 0–1,000,000 inclusive.
The sum of **declared** budgets cannot exceed 1,000,000. Unused fuel from
one step never increases another step's budget.

All programs must pass normal DUR3 verification before any step runs.
They must declare the same number of slots. The initial caller snapshot
must have that length, including for unused slots. A step runs on its
own staged slot values and fresh registers with the prior returned state
as input. No step sees pre-batch or intermediate states except through its
own input snapshot. After all steps return, the final state commits with
the return value of the last step. On any trap the entire batch's staged
state is discarded, including writes from earlier returned steps. Report
only the failing zero-based step number and that step's trap, instruction
index and **embedded-program-relative** byte offset. Total `fuel_used`
includes earlier successful steps and the failing step, using the existing
DUR3 charging rule; later steps do not run. The state supplied by the
caller is unchanged in both outcomes.

The codec reports a zero-based offset into the batch for invalid fields or
embedded bytecode. Invalid request files, incompatible arity, verification
or publication errors exit nonzero without an outcome. A genuine VM trap
is a regular rollback outcome and exits zero. These commands create new
files only, using the same staged/no-overwrite publication as ordinary
snapshots. The directory must support the same hard-link operation.

```text
dur make-dur3-batch NEW.d3b FUEL FIRST.durb [FUEL NEXT.durb ...]
dur run-dur3-batch INPUT.d3b INPUT.d3s NEW.d3s
```

On execution, the CLI emits one newline-terminated compact JSON object.
Integer `value` is an exact decimal string; indices, step count, trap code,
and fuel are JSON integers. Field order is fixed:

```json
{"profile":"dur3-batch-v1","outcome":"committed","steps":2,"value":"42","fuel_used":10}
{"profile":"dur3-batch-v1","outcome":"rolled_back","step":1,"trap":1,"pc":0,"offset":8,"fuel_used":5}
```

D3B1 is not an implicit mode of the existing VM commands. It is not a
distributed commit, signed proposal, consensus protocol, external host
capability, or evidence that the whole language is stable.
