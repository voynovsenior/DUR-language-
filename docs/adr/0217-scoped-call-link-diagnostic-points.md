# ADR 0217: locate direct scoped call resolution failures

A scoped linker failure while resolving a written call target can name
its original source position in check-JSON. The load-stage primary range
points to the first ASCII byte of the written callee, in the file
containing the call. It does not point to the missing module, the
declaration of a hidden symbol, or the rewritten internal name.
A failed nested call keeps its own location.

The one-byte point follows the existing load diagnostic convention.
Stage, code, human message, error precedence, lexical rules and module
visibility do not change. Errors in imports before a call is reached,
non-call symbols and synthetic calls without an original range are not
assigned an inferred position.
