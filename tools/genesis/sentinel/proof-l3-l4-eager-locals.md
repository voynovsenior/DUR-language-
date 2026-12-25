# Conditional checked eager root bindings (Phase63)

Phase62 conditional proof admission additionally accepts immutable scalar root
bindings in bounded acyclic pure calls or the selected function itself. At most
eight sequential slots per function (canonical `bind 0` ... `bind 7`); each binding
consumes the sole typed stack value. Only earlier initialized slots may be read.
All branch arms inherit the immutable bindings; branch-local declarations,
updates, aliasing, loops, FFI and effects remain unsupported at the admitted IR level. Source assignments already lowered by the trusted compiler into fresh immutable IR slots may be admitted; this is not a proof of source lowering. The previous call,
branch, operation, expansion and solver bounds remain in force.

A binding's initializer may perform checked arithmetic or a bounded pure call.
The symbolic interpreter records the already computed value once, and records
the initializer's error separately. Each subsequent local read reuses the value
with an OK error (does not re-evaluate). Before returning from a function, the
accumulated initializer errors are folded from first to last ahead of the
body's value/trap, preserving eager initialization even for unused values.
The parent call still prioritizes its argument errors ahead of callee execution.
Both branch arms are independently checked but only the selected branch's error
is observable. The concrete interpreter separately executes initializers in
order and halts on the first trap. SAT witnesses are checked against the
original canonical VM under the explicit precondition. No normalized or
optimized program is substituted for original replay.

Old leaf/call-only SMT queries and receipt shape are unchanged. Reports using
root locals include a `local_bindings` count of syntactic binds across the
admitted module for each side (not dynamic visits). Call expansion counts
retain the prior meaning (syntactic operation expansion). This is
solver-relative conditional L3/L4 proof, not a certificate, whole-program
proof, memory guarantee, machine proof, source-level correctness proof,
proof of fuel/trace/locations, or proof under unprovided preconditions.

Tests cover exact checked cancellation and a range postcondition, unused
initializers and two distinct trap categories in ordering, conditional
non-execution of an inactive branch, pure calls with local checked initializers,
malformed slots, stack mismatch, updates and branch-local declarations.
A 10-vector independent arithmetic oracle checks both the concrete interpreter
and actual original pinned DUR VM over signed extremes and Bool selection.
