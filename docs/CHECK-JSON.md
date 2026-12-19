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
errors from that stage. Ownership conflicts can additionally carry optional structured primary and
related source ranges, with half-open byte offsets in the original file. These
fields do not constitute full parser recovery or per-rule diagnostics.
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
It saves parsing for unchanged files, not checking or linking. Use only a
project under the caller's control as with ordinary local checking. See
[ADR 0148](adr/0148-local-check-syntax-session.md).
