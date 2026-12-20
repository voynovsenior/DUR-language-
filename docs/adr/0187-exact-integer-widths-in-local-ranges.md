# ADR 0187: checked local ranges at ordinary integer widths

A local ascending `for (T item in start..end)` uses the declared ordinary
integer width T, including int/int64, uint/uint64, byte/uint8, the remaining
8-, 16-, 32- and 128-bit types, and uint256. Direct arithmetic literal operands in a bound
receive that numeric context, without retagging typed values or implicitly
converting them. Function arguments and indexing retain their own ordinary
context rules. Both bounds are evaluated once, start before end and
before the new binding exists. The right end is exclusive. A reversed or
empty range executes zero iterations.

The private cursor advances before entering the body; thus continue consumes
one element. Inside the body the iteration value is immutable and local.
The guard guarantees the advance is representable even when the end is the
maximum value of T. Shifts and other arithmetic in the bounds still have the
ordinary checked semantics. No inclusive range syntax or alternate stepping
is added. The existing deterministic and hosted C ABI type restrictions
remain in force; int/int64 ranges retain their previous lowering.
