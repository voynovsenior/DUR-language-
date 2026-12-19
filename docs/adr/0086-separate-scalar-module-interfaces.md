# ADR 0086: separately checked pure scalar module interfaces

This slice independently compiles and checks standalone provider modules to
public signature artifacts. A consumer can then be checked without any of the
provider source files. This is separate **interface** compilation, not a
machine-code object linker or a stable-profile claim.

A provider has an ordinary module header, such as `module lib.math;`, no
imports, no `main`, and at least one explicitly `pub pure` function. Public
signatures are nongeneric and have only `int`/`int64` and `bool` argument
and result types. Parameters have positional types; changing their source
names does not change the interface. All provider function bodies, including
private ones, must pass the existing deterministic native scalar checks.

```sh
dur-next emit-interface providers/math.dur > math-supplied.duri
dur-next verify-interface providers/math.dur math-expected.duri
dur-next check-with-interfaces app/main.dur math-expected.duri math-supplied.duri
```

The expected file is the consumer's independently reviewed/pinned contract.
The supplied file is generated in the provider's independent compilation.
Each pair must match exactly, including the module identity, every export,
argument order and result type. A substituted incompatible interface is
rejected before consumer checking. Keep the expected interface from trusted
source control: a party allowed to replace both files can change the contract.
`verify-interface` separately recompiles a concrete provider source and
compares its public contract before a source-based build; it does not attest
to the identity of the provider or pin its implementation bytes.

A version 1 artifact is canonical ASCII with terminal LF. The first line is
`DUR-PURE-SCALAR-INTERFACE-1`, the second the dotted module path, then one
row per public function in bytewise name order: result type, function name,
and zero or more positional parameter types separated by exactly one space.
Canonical type names are `int` and `bool`. Limits are 64 exports, 8
parameters per export, 24 KiB per artifact and 16 distinct interface pairs.
Unknown versions, duplicates, malformed rows, unused bindings and attempts
to bypass the direct scoped import rules are errors.

`check-with-interfaces` requires a scoped entry and performs check-only
resolution against these contracts. It does not emit code, produce a binary
or execute provider bodies. The ordinary `build`, `run` and emit commands
never consume these artifacts and still require the real provider source.
The latter protects against accidentally linking any check-only body.
