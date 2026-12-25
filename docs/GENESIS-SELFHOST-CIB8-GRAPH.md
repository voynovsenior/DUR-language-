# CIB8 bounded three-helper graph
A separate executable source format: pure int/bool main with up to 4
typed scalar parameters, exactly two typed immutable call bindings and a
terminal call. Example:
`pure int main(int a){int x=left(a);int y=middle(x);return right(y);}`
Three named CIB5 helper files (left.dur, middle.dur, right.dur) each execute
exactly once in the declared topological order. Calls map up to 4 direct
parameter or earlier call-result names, including fanout/duplication; forward,
self and repeated-target references are rejected. No calls from helpers,
recursive graph, arbitrary caller expressions, or conditional invocation.
CIB8 wire: magic, arity, argument type tags, result tag, then three stage
records (helper id 0..2, result type, arg count, slot map), followed by three
u16-length-prefixed CIB5 blobs ordered by helper id. Every stage and every
helper is fully verified before argument processing/execution. CIA8 argument
format is the canonical typed CIA5 form with distinct magic. Actual typed
results are stored as slots and forwarded without text conversion.
The first runtime trap stops all later stages and is reported as
STAGE N TRAP overflow PC (zero-based stage and precise callee-local instruction
index). Existing CIB1–7 formats unchanged; not a general language graph.
