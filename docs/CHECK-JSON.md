# DUR Next machine-readable check diagnostics

`dur-next check-json FILE.dur` and `dur-next package check-json DIR` write one
UTF-8 JSON document on stdout and leave stderr empty when checking a correctly
invoked command. They do not invoke the Rust toolchain. Usage errors (such as
a missing CLI argument) are not compiler diagnostic reports.

Exit status 0 produces exactly the existing success representation:

```json
{"ok":true,"diagnostic":null}
```

Exit status 1 reports a failure. The existing `severity` and human-readable
`message` fields are retained; two string fields identify the stage and its
stable code.

```json
{"ok":false,"diagnostic":{"severity":"error","message":"main.dur: byte 20: unsupported character","stage":"load","code":"DUR-E-LOAD"}}
```

| stage | code | What failed |
|---|---|---|
| `project` | `DUR-E-PROJECT` | Package directory, `dur.project`, or declared entry selection |
| `load` | `DUR-E-LOAD` | Source path/read, decoding, import resolution, or parsing a source file |
| `type` | `DUR-E-TYPE` | Declaration, name, or type checking, including trait resolution |
| `ownership` | `DUR-E-OWNERSHIP` | DUR byte-loan or move analysis after successful type checking |

Read fields with a JSON parser rather than matching field order or interpreting
`message`. Message wording and human-readable offsets are not API fields.
The report describes the first failed stage, and the message can give multiple
errors from that stage. Ownership diagnostics for live-loan conflicts,
use after a move, or use before initialization can carry optional structured
primary and related source ranges, with half-open byte offsets in the
original file. The primary range points to the failed access. The related
range points to the live loan, move, or declaration without an initial value.
See [ADR 0045](adr/0045-ownership-diagnostic-ranges.md).
Unresolved locals, invalid field projections and assignments to immutable
locals can carry a single primary range in a type diagnostic. Named call
type errors can highlight the written callee without its argument list
or trailing trivia. An argument diagnostic with its own location keeps that
more specific range. A wrong return value highlights its written
expression, or the `return` keyword for a missing value. See
[ADR 0213](adr/0213-type-diagnostics-locate-callee.md) and
[ADR 0219](adr/0219-return-type-diagnostic-ranges.md).
A binding initializer or an integer range bound of the wrong type can
highlight that written expression without replacing a more specific
inner diagnostic. See [ADR 0222](adr/0222-initializer-diagnostic-ranges.md).
A non-Boolean branch or loop condition can highlight its written
expression. See [ADR 0225](adr/0225-condition-type-diagnostic-ranges.md).
A load diagnostic from the lexer, parser or module header can also carry a
single primary range: one original UTF-8 scalar, or an empty range at end
of input. These ranges identify the original source, including in an imported
file or in a supplied entry overlay. A failed scoped lookup of a named
call can similarly point to the callee's first original byte. I/O and
malformed UTF-8 do not acquire a guessed range. See
[ADR 0201](adr/0201-source-syntax-ranges.md) and
[ADR 0217](adr/0217-scoped-call-link-diagnostic-points.md).
These fields do not constitute full parser recovery or per-rule diagnostics.
Older DUR Next builds do not supply the two
added fields.

For tool version discovery without loading a project, use
[`dur-next --protocol-json`](adr/0056-cli-protocol-discovery.md).

## Repeated checks in a local development session

`dur-next check-session FILE.dur` accepts a succession of `check` lines on
standard input. Each yields a flushed line containing the ordinary checker
report and per-request reuse counts:

```json
{"schema":1,"cache":{"hits":1,"misses":0,"files":1,"source_bytes":22},"report":{"ok":true,"diagnostic":null}}
```

Compiler diagnostics do not stop the session. Send EOF when finished.
Exit status at EOF describes the session transport, not the last diagnostic.
This opt-in 2.1.5 development interface does not change `check-json`.
The session saves parsing for unchanged files. When the complete reachable
project and its import policy are identical to the last completed load, it
also reuses the linked-and-checked report. It still reads the files and
validates paths and import policy. Use only a project under the caller's
control. See [ADR 0148](adr/0148-local-check-syntax-session.md) and
[ADR 0203](adr/0203-exact-check-session-report-cache.md).

## Several entry files at once

`dur-next check-batch-json ENTRY.dur [ENTRY.dur ...]` checks up to 32 entries.
Its response has `schema: 1`, an aggregate `ok` boolean, and ordered
`reports` containing one ordinary check result per argument, including
duplicates. A failed entry does not skip later checks. If any entry fails,
the exit status is 1 and stderr remains empty; bad argument counts are usage
errors instead. Within one batch, byte-identical unlinked syntax can be
reused without reusing module resolution or visibility.

## Validating an unsaved entry

`dur-next check-overlay-json ENTRY.dur` checks up to 65,536 bytes of UTF-8
from stdin in place of the existing entry's text. Imports still use the
local saved project; there is no overlay for dependencies. The command
neither writes nor creates the entry, and any entry error ranges refer to
the bytes supplied on stdin.

`dur-next check-project-overlay-json ENTRY.dur` also accepts bounded
snapshots of reachable dependencies, in the byte format described by
[ADR 0220](adr/0220-bounded-reachable-source-overlays.md). It checks them
against the same saved import policy and never writes buffers to disk.
Pull diagnostics in the editor use this interface when advertised,
using a persistent [overlay session](adr/0221-cached-project-overlay-sessions.md)
when advertised and falling back to the single-entry command with earlier
compilers.

## Deterministic admission

`dur-next check-deterministic-json ENTRY.dur` (or
`dur-next package check-deterministic-json DIR`) performs the established
frontend and deterministic profile checks, including verified control-flow
admission. It neither builds a binary nor runs it. Ordinary syntax, type
and ownership failures keep their original stages; deterministic admission
failures use stage `profile` and code `DUR-E-PROFILE`. The output shape and
exit status otherwise match `check-json`.

The CLI advertises these interfaces separately in `--protocol-json`.
An older compiler that lacks one of the keys does not implement that
command's documented development protocol.

## Measuring the frontend

`dur-next check-metrics-json ENTRY.dur` optionally wraps the same diagnostic
in schema 1 with `load_ns`, `type_ns`, and `ownership_ns` observations.
A stage that was not reached is null. A stage that completed or reported
an error has an elapsed monotonic time in nanoseconds. This is a local
diagnostic profiler, not a stable performance guarantee, and does not
perform backend code generation.
