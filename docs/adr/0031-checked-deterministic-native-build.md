# ADR 0031: deterministic admission inside native build

The scalar admission rule in ADR 0017 originally applied to a check-only
command. A later plain build loaded the project again and did not opt into
that rule. The new `build-deterministic`, `run-deterministic` and
`emit-rust-deterministic` commands check the exact parsed project handed
to code generation. Validation finishes before the backend starts, even
for unused imported definitions. The package check/build/run variants
use the same policy. If admission fails no new binary is published.
Ordinary build/run remain unchanged.

This is validation of the loaded compiler tree. It does not create a
filesystem snapshot for a project that is concurrently being edited.
The compiler treats the selected workspace and native toolchain as trusted.

The allowed project contains bounded scalar control flow with checked integer
operations, plus the same statement and recursion limits as the general
native runtime. It cannot call the host library, use floating-point, files,
time, random inputs or sockets. The native wrapper may print the final
integer or report a controlled execution failure. This does not imply a
fixed gas schedule shared with the VM, a canonical ledger encoding, a
transactional state store, or a consensus protocol.

The independent test vector `examples/deterministic-ledger214` replays a
few transitions of a pure bounded two-account model and agrees in debug,
speed and size profiles; rejected input preserves the supplied state.
