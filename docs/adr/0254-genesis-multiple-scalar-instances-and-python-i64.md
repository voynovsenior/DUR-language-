# ADR 0254 — bounded multiple scalar instances and typed Python integers

Status: experimental extension of ADR 0253, not general generics. A single
unbounded template parameter with at least one directly typed input can
now have explicit `::<bool>` and `::<int>` uses in a single program. First
check the original generic frontend, collect all choices in ordinary
functions (including unexecuted terminal branches), prevalidate every name
and resource bound, then specialize direct annotations and rewrite calls.
One concrete choice retains the historical original function name and wire;
two choices use deterministic `__genesis_bool` and `__genesis_i64` suffixes.
Reject any collision with original functions or bindings, builtin/reserved
names, generated names, 128-character name limit or 128-function expansion
limit. Both clones retain original source spans. The concrete program passes
the ordinary deterministic frontend; canonical IR8 stays unchanged. Generic
calls in templates, inferred selections, unused templates, multiple type
parameters, traits, mutation and other unsupported constructs still refuse.
Recovery yields the concrete monomorphic representation, not original
source templates. These names are experimental IR symbols, not a stable ABI.

Typed Python source import extends the explicitly annotated pure fragment
with signed `int` (domain exactly [-2^63, 2^63-1]) and Bool, mixed signatures,
immutable typed bindings, same-type equality, signed integer comparisons,
bitwise operators with Python precedence and a nullary typed int main.
Integer `+`, `-`, `*`, and nonliteral syntax unary minus require a static
known i64 result at every arithmetic intermediate; emitted arithmetic is
still checked IR8, not unbounded Python integer arithmetic. Dynamic such
arithmetic, overflow, //, %, shifts, bool coercion and chained comparisons
are refused. Type annotations define the input contract; arbitrary Python
is not admitted or executed by the import path. Legacy IR1–7 and old Bool
fragment output are preserved.

Studio inspection is separate read-only explicit IR8/LLVM-text generation
from an immutable active-buffer snapshot. No automatic execution, writes,
proof claims, native binary disassembly, or external LLVM invocation.
Three fixed LLVM target triples come from the trusted existing compiler.
Stale/invalid input cannot yield displayed stale results. Bounds are
64 KiB source, 256 KiB IR, 2 MiB LLVM output and a ten-second timeout.
