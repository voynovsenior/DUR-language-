# ADR 0143: nonreturning native procedures

`never` is a return-only type. Its body must provably have no normal
fallthrough, and may not use a return statement. A standalone call
to a never procedure checks and evaluates all arguments as usual but
does not continue. No never-typed local, parameter, or implicit
bottom-type conversion in value expressions is added here.

Verified IR represents the call as a dedicated terminator. It checks
the actual callee's return type, the exact typed argument stack and
the absence of a value or continuation. Ordinary AST lowering uses a
native diverging Rust procedure. Runtime metering remains in effect;
a nonreturning loop cannot exhaust the host's execution indefinitely.
The deterministic profile, C ABI and portable VM formats are unchanged.
