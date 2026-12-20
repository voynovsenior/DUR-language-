# ADR 0228: bind diagnostic location checks to source fixtures

A rejection fixture may require the exact primary location or explicitly
require its absence. A fixture with a primary location may also require
the exact related location or explicitly require its absence. An omitted
location expectation preserves the original message-only fixture contract.
This is backward-compatible with version 1 fixtures.

Location expectations use project-relative file names and half-open byte
ranges into the exact fixture input. Use the same diagnostic shape rules
as the CLI protocol (in particular, pin both sides of an ownership conflict)
and also bound each expected span by the referenced
fixture file. A layout mismatch fails the fixture even when stage, code
and message match. A syntax error at end of input may have a zero-width
location. Offsets refer to raw bytes even for malformed UTF-8 fixtures.

The diagnostic-spans draft is intentionally check-only. It still requires
both an accepted and a rejected program for each rule. This is not a
frozen inventory or complete language conformance evidence.
