# ADR 0261 — linear scalar mutation, Python tuples, portable typed packages

Experimental typed profile. Explicit initialized mutable root scalar locals
may be assigned in a linear root prefix, including all checked i64 compound
operations and plain Bool assignment. Validate the original full
type/ownership frontend first, lower each write to a fresh collision-checked
immutable SSA-like binding, preserving earlier values and RHS/compound
operation evaluation in order including overwritten values and traps.
Recheck the generated concrete program and unchanged IR8 validator.
No mutation of parameters/references/aggregates, branch-local writes/joins,
loops, mixed aggregate/generic modules, inferred mutable locals, or unsafe
alias changes. Previously accepted immutable IR bytes are unchanged.

Python source-only import supports explicitly annotated immutable nested
local tuple literals, 3 levels, 1..8 per node, up to 32 scalar leaves, scalar
direct nonnegative literal index projection. Preserve eager shape and order,
local known-i64 witnesses and earlier source semantics; no negative,
dynamic/slice/Bool index, ABI, aliases, tuple calls/returns or mutation.

Portable DURPKG 1 is a bounded canonical single-file envelope of existing
typed manifest, ordered raw source units, lock and exact IR; pack only a
valid external-lock-pinned built project. Verify independently pinned
package SHA before parsing, re-admit source in memory and regenerate exact
lock and IR, enforce Shield budget. Import only publishes generated canonical
project.durir to an explicit existing directory with no-clobber; no execute,
arbitrary path extraction, compression, external registry or package-controlled
native binary. No publisher signature or OS sandbox claim.

Independent Sentinel L4 straight-line all-i64 local sequence admits
1..128 immutable sequential bindings, exact prior-only local reads with one
terminal return; normalize each expression using previous total constant
and neutral rules. Compare complete ordered normalized sequence and return,
never inline, substitute, delete or move bindings; earlier values/fault
order remain. Only return/first trap category equivalence, not fuel/trace,
source correctness, native code or whole-program certificates.

Studio actual pinned artifact verification requires blank independently
entered expected SHA and explicit bounded budget, never derives trust
from displayed project hash. Fixed read-only command, strict canonical
schema and pin/budget equality, selection/dirty/epoch invalidation. Report
actual lock/IR SHA, resource bound and executed=false. No implicit run/build.
