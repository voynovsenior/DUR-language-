# Genesis structured async source (experimental)

Compile a pure IR8 module as usual, and use an explicit `async flow` source file:

```dur
async flow {
    int a = spawn add(20, 22);
    bool positive = spawn is_positive(await a);
    int result = spawn select(await positive, await a, 0);
    await result;
}
```

```
dur-genesis typed lower-flow program.dur --flow example.durflow
dur-genesis typed async-flow program.dur --flow example.durflow --workers 4
```

This additive **source-level bounded structured task profile** compiles typed named future handles to `DURFLOW 1`, with canonical integer/boolean literals and explicitly awaited prior scalar results. All tasks must be observed through a dependent spawn or unique terminal `await`; all tasks are joined before completion. Every declaration explicitly names its scalar result type (`int`/`bool`), independently checked against the pure IR8 signature. A future result is a scalar copy, so repeated dependency use is allowed. No direct handle-to-value coercion, mutation, escaping handles, detachment, forward references, nested/general async functions, arbitrary expressions, external I/O, arbitrary event loop, cancellation of running work or suspension of native stack frames. The existing DUR language parser and IR8 wire are unchanged. This source file is its own bounded grammar; it is not accepted as ordinary DUR code by `typed ir`.

Compilation rejects duplicate or malformed names, unknown functions, mismatched declared/argument types, wrong arity, missing/unobserved awaits, and all malformed/oversize input before workers start. ASCII source up to 16,384 bytes; `//` comments and ASCII whitespace allowed. Max 64 tasks; up to 16 arguments per task. Runtime accepts the same resource caps as `typed flow` (1–8 actual host workers, 65536 fuel and 4096 logical live scalar slots/job). All validation is before work. Dependency traps cancel only dependent tasks, no execution of cancelled work. `async-flow` reports future names and terminal await indices in source order plus the exact nested existing flow report. `lower-flow` emits only the underlying task graph: names and terminal selections are source-only report metadata, not runtime semantics. No broad language async or borrow/race safety claim.
