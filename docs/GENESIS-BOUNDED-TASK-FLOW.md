# Genesis bounded typed task flow (experimental)

`dur-genesis typed flow INPUT --jobs JOBS --workers N [--fuel N] [--slot-budget N]`

This additive command schedules a bounded DAG of pure scalar VM invocations. It is not language-level `async`/`await`, cancellation of running threads, shared mutable state, race verification or an OS sandbox. Example canonical jobs file (LF-terminated, single spaces):

```
DURFLOW 1
job add 20 22
job positive @0
job select @1 @0 0
```

`@N` copies the scalar result of an earlier zero-based task. Literals are canonical signed i64 or `true`/`false`; no coercion. Every function signature, reference, type, resource bound and module validates before work begins. Backward-only references rule out cycles. All dependency-free tasks run in wave zero; each later task has wave equal to one plus the maximum predecessor wave. Ready tasks in a wave execute using actual scoped host workers (the existing `typed parallel` executor), joined before proceeding. Results are returned in original task order. Each task has its independent VM fuel and logical scalar slots. A semantic trap cancels dependent tasks before execution; if multiple direct predecessors did not return, the lowest direct predecessor index is recorded. Cancellation propagates; no result, worker, slot or fuel report is invented for cancelled tasks. Independent branches continue. Infrastructure errors abort the entire command.

Limits: 1–64 tasks, 1–8 workers, <=65536 fuel and <=4096 logical live scalar slots per task. The total configured fuel ceiling is `tasks*job_fuel`. `concurrent_slot_limit` is the maximum actual number of workers in any wave times the per-job slot budget; this excludes host memory, immutable module, retained report values and scheduler overhead. Waves with no runnable tasks report zero workers. Worker ordinals are deterministic per wave, not OS IDs. Existing IR8 wire and `typed parallel` reports remain unchanged. No general async language feature or runtime cancellation claim.
