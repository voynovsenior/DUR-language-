# ADR 0236: Genesis reference execution and bounded trace

A new opt-in executor operates only on the already admitted Genesis IR1/2/3,
not the legacy DVM, consensus system, native binaries or arbitrary DUR programs.
It implements checked signed i64 arithmetic, initialized immutable locals,
signed comparisons, acyclic calls and lazy terminal branches. Every input
module must first pass normal Genesis validation. Individual functions can
be run with the declared number of signed i64 arguments.

Each executed opcode costs one fuel, including a Call and explicit IR3 Ret.
The implicit IR1/2 result has zero additional cost. Before any opcode,
exhausted fuel traps without charging that opcode; checked arithmetic
overflow occurs after the opcode is charged. The first fault propagates
unchanged through caller frames, identifying function, zero-based opcode
index and that function's coarse source span. Unexecuted branches and later
operations do not consume fuel or trap. No environmental effects, memory
addresses, host runtime or nondeterministic operations are available.

Tracing is optional. A trace contains Before and After events for successful
operations with function name, frame depth (starting at 1), opcode index,
coarse source span, opcode, cumulative charged fuel, typed operand stack
and initialized locals. A trapped instruction has only its Before event.
For Call, the caller's Before precedes the callee's events, and its After
appears only upon successful return. Arguments are not duplicated in the
snapshots; Arg instructions reveal loaded arguments and the invocation
arguments belong to the initial request. Snapshots are an inspectable
execution history, not actual reverse execution or a debugger for native code.

Limits: fuel at most 1,000,000; trace requested count at most 4096; cumulative
stack/local values in recorded snapshots at most 65,536. The trace is an
uninterrupted prefix, with an explicit truncation flag when an event would
exceed either bound; disabled tracing yields an empty untruncated trace.
Execution continues independently of truncation. All existing validation,
acyclic-call-depth and conservative expanded-operation limits remain in
force. This is a deterministic reference implementation, not a consensus
tariff, certification or proof of machine-code equivalence.
