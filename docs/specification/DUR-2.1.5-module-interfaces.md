# DUR 2.1.5: source-isolated scalar module interfaces

Partial executable inventory for [ADR 0086](../adr/0086-separate-scalar-module-interfaces.md).
This tranche covers only `emit-interface`, `verify-interface` and
`check-with-interfaces`: they emit or check signature contracts and never
produce a native consumer binary. Native provider-object and linking
workflows (including `link-dur`) are separate and are not exercised by
this tranche. [ADR 0090](../adr/0090-separate-linux-provider-objects.md)
describes the Linux x86-64 provider object boundary. This tranche is not
evidence of general separate compilation or stable release eligibility.

### `DUR-INTERFACE-PROVIDER`

A standalone source provider has a plain dotted module header, no imports,
no `main`, and 1–64 public functions. Exports must explicitly be `pub pure`,
nongeneric and typed only with scalar int (or int64) and bool in both
parameters and results. An exported function takes at most eight parameters.
The compiler checks all real provider bodies, including unused private
helpers, against the deterministic scalar subset before emitting an interface.

### `DUR-INTERFACE-CANONICAL`

A version-1 artifact is ASCII text with terminal LF. Its first line is
`DUR-PURE-SCALAR-INTERFACE-1` and its second is the defining module path.
The remaining nonempty rows contain return type, exported name and zero or
more parameter types, separated by one ASCII space. Rows are ordered by
export name and unique. Canonical types are `int` and `bool`. Source
parameter names, private definitions and source order do not appear in the
artifact. An interface with a malformed header, row or module path is rejected.

### `DUR-INTERFACE-BOUNDS`

The wire limit is 24 KiB and each wire export has the 64-export and
eight-parameter limits. A consumer passes 1–16 pairs of expected and
supplied artifacts. Each module identity may be bound once. Limits are
checked independently of whether a subsequent consumer references an export.

### `DUR-INTERFACE-PIN`

The consumer checks the supplied artifact against an independently
selected expected interface before loading consumer source. A pair matches
only when the module identity and all signatures match, including every
export name, result and ordered parameter list. `verify-interface` also
checks a real provider source by recompiling the contract. Compatible
signature bytes deliberately do not attest implementation behavior or the
identity of the producer.

### `DUR-INTERFACE-CONSUMER`

The consumer entry opts into scoped mode. The check-only resolver exposes
only bound public functions and applies the ordinary per-module direct
import and full-name rules. A loaded transitive interface is not an alias or
re-export. It type-checks calls by their canonical signatures; using an
unexported, wrongly typed or unimported call is an error. Every supplied
binding must actually be loaded.

### `DUR-INTERFACE-ISOLATION`

`check-with-interfaces` uses the selected contract without reading a source
provider for that bound module. Successful output says check only and emits
no code. Ordinary emission never reuses a check-only declaration or the
previous invocation's artifact; it resolves the real source. A file with
the same logical module path cannot silently replace a bound interface in
the check-only route.

Run `python3 tools/release/module_interfaces215.py --compiler /path/to/dur-next`.
The executable tranche compares exact CLI stdout/stderr with an empty PATH
and no Cargo or Rust executable, including exact contract output and
negative tests for each rule. It supplements the standard-format
language cases; it does not change the frozen spec schema or authorize a release.

### Review and replay at an exact commit

A full freeze review exports the original interface arguments, files and exact
exit/stdout/stderr in a separate `module_interface_review` object. They are not
ordinary check/run fixtures: changing even one interface operand or output byte
is not an equivalent test. To reproduce the review and run only this suite:

```sh
rev=$(git rev-parse HEAD)
python3 tools/release/freeze_review215.py --commit "$rev" --full > review.json
python3 tools/release/interface_review215.py --commit "$rev" --review review.json --compiler /path/to/dur-next
```

Replay compares the declarations against that Git commit before execution and
also checks the CLI left every input unchanged. The caller supplies the compiler;
its version is checked, but its correspondence to that Git commit is not attested.
Neither command freezes rules or approves a release.
