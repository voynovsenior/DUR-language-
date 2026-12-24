# Typed Shield live scalar-slot budgets

This opt-in resource limit applies to the validated Genesis typed scalar VM.
It counts simultaneously live logical **argument values, initialized immutable
locals and operand values** across all active call frames. It does not measure
bytes, host allocator capacity, Rust stack/temporaries, native machine memory,
trace copies, operating-system resources or general memory safety.

```
dur-genesis typed shield program.dur --function main --slot-budget 8
dur-genesis typed run program.dur --function main --fuel 100 --slot-budget 8
```

The static pass first validates the program, then conservatively computes a
bounded call graph envelope for the selected entry. A call adds the child's
bound to retained caller arguments, locals and operands not moved into the
callee. Cycles, malformed stacks, invalid calls and overflow are rejected by
existing validation/arithmetic checks. All syntactically reachable branches
contribute to the bound even if one cannot execute. A caller-supplied scalar
slot limit below this conservative bound refuses execution **before** the
program runs. The VM also checks active logical counts around actual opcodes
and recursive calls, tracking its peak. A counter breach is an invariant error,
not an invented arithmetic trap. The trace must be off in budget mode: trace
snapshot memory is a different resource. Existing fuel bounds still apply.

Without the new flag, old JSON and IR wire behavior remain unchanged. When
specified, Shield returns `slot_budget`/`max_live_scalar_slots`; run returns
`slot_budget`/`static_live_scalar_slots`/`peak_live_scalar_slots`. These are
counts of values, not bytes or a general certificate.

The sample `examples/genesis/typed_slot_budget.dur` returns 43 with static and
observed peak 8, fuel 21; budget7 refuses without output. Tests cover caller
residual operands, anonymous branch paths, explicit args and locals, checked
arithmetic, first-trap/fuel, unused function exclusion and a private direct
runtime test intentionally bypasses the static gate to prove the monitor
rejects undersized limits at execution.
