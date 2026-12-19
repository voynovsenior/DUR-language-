# ADR 0124: verified native propagation of shallow scalar sums

This extends ordinary verified native IR for the checked postfix `?`
specified in ADR 0024. Both the operand and function result must be
shallow scalar Option/Result shapes from ADR 0119. The success types
may differ. The sum family must match, and Result must preserve the
exact scalar error type and payload. The deterministic native/provider,
C ABI, VM, freestanding, and wire profiles are unchanged.

Lower one operand evaluation followed by a propagation terminator.
On success its one explicit CFG edge keeps the preceding operand stack
and definite-initialization state, then appends the scalar payload. On
failure, return None or the identical Err from the enclosing function.
There is no failure edge into the rest of the statement. A suspended
checked offset or field capture is kept exactly on success and abandoned
on early return; no pending assignment or later operand executes then.
Previously completed effects are not rolled back. This is safe for the
admitted Copy values and non-owning internal markers; nesting, affine
or other unsupported layouts remain on the existing checked AST path.

The verifier checks the consumed shape, exact error compatibility,
success-edge types, initialization and metering, including any loop
using that success edge. Native Rust emits an exhaustive match without
implicit error conversion. Dispatch/early return introduces no tick.
The existing structural sum-slot cap includes aggregate values that
cross the success edge and two structural cells for the constructed
failure residual, even though it is returned directly.
