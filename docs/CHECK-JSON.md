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
errors from that stage. This interface does not add structured source ranges,
per-rule codes, or parser recovery. Older DUR Next builds do not supply the two
added fields.

For tool version discovery without loading a project, use
[`dur-next --protocol-json`](adr/0056-cli-protocol-discovery.md).
