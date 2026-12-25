# Typed Genesis: bounded parallel independent jobs
`dur-genesis typed parallel INPUT --jobs JOBS --workers N [--fuel N] [--slot-budget N]`
runs actual scoped Rust host worker threads, not sequential simulated jobs.
JOBS is a canonical LF-terminated text file with header `DURJOBS 1` and 1..64
rows `job FUNCTION ARG ...` using one ASCII space, canonical signed i64 or
true/false scalar arguments. Each job names an admitted pure IR8 function.
The whole module, all signatures and every per-job static logical slot
bound are validated **before** worker creation. Up to 8 actual workers are
launched (limited by job count); deterministic round-robin assignment, one
independent VM state per invocation, immutable shared module only.
Per-job fuel <=65,536, logical slot budget <=4,096; aggregate configured
fuel <=4,194,304 and concurrent logical slot cap <=32,768. These are VM
instruction/logical-cell bounds, not host CPU time or physical RAM caps.
All completed rows including semantic traps are returned in input order.
Worker creation/join/invariant errors fail the whole batch; no partial
output. No trace snapshots, user-shared mutable state, general async syntax,
locks, atomics or language-level data-race theorem is claimed. Existing
serial VM and all IR wires remain unchanged.
