# ADR 0189: exact type diagnostic locations for unresolved local names

A local value use that fails to resolve in the checked frontend may include
one primary source range in the existing JSON diagnostic. The range uses
the original file and UTF-8 byte offsets from the AST. This initially
covers direct value names and unresolved roots of field projections; it
does not estimate offsets for type inference errors that do not carry
the relevant source location. Old severity, stage, code, message, and
process exit behavior are unchanged. Ownership diagnostics may still carry
both their primary and related ranges. A capability in CLI discovery
marks support for the single type range.

Invalid field projections use the original parsed projection span.
Assignments to an immutable local use the original assignment target span.
When an inner local name or projection is unknown, the reported span is for
the failing inner use rather than a larger containing statement.
