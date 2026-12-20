# Ordinary native values: draft conformance tranche

This tranche is explicitly incomplete. It does not cover the full language,
change deterministic profiles, define a portable ABI, or allow release.

### `DUR-VALUES-NARROW`

Checked signed and unsigned 8-, 16- and 32-bit integers have exact mathematical
limits. A contextual integer literal outside the target range is rejected;
mixed typed operands are not implicitly converted. Addition, subtraction and
multiplication trap on overflow. Numeric checked casts use the existing
`Result<T,CastError>` contract.

### `DUR-VALUES-WIDE`

Explicit `int128`, `uint128` and `uint256` have their declared bounds even
when a literal needs more than 64 bits. In an unconstrained context a large
literal does not implicitly infer a wide integer. Narrowing uses checked casts,
which distinguish a representable target value from an out-of-range value.

### `DUR-VALUES-TUPLE`

Tuple shape and member order are structural and exact. A singleton literal
requires a trailing comma. A numeric projection must be in bounds for the
actual arity. Only bounded Copy elements are admitted. Construction evaluates
members once, from left to right, before any projection observes the result.

### `DUR-VALUES-BINARY`

`float32` literals in a binary32 context are rounded directly to binary32;
non-finite literals and non-finite arithmetic are disallowed. Integral
narrowing is checked. Binary32 and binary64 are distinct types rather than
implicitly promoted operands.

### `DUR-VALUES-FLOATLEX`

A floating token starts with one or more ASCII decimal digits. If a
decimal point begins a fraction, at least one digit must follow. An
exponent is `e` or `E`, optionally followed by `+` or `-`, and then one
or more digits. A floating token must have a fraction or an exponent.
The two periods of an ordinary local range are not a fractional point.
A sign on the value is an operator, not part of the numeric token.

No numeric separators, suffixes, nondecimal float prefixes, whitespace
or comment trivia are allowed inside a floating token. These lexical
rules precede target-width selection. The finite binary64 admission
check and binary32 contextual rounding are separate from this grammar.
See [ADR 0212](../adr/0212-width-neutral-floating-literal-syntax.md).

An independent spelling check transcribes the [2.1.5 grammar extension](DUR-2.1.5-ordinary-floating.ebnf)
to an ASCII regular expression, submits generated positive and negative
tokens in both ordinary widths, and checks width-dependent finite controls
separately. Run `python3 tools/release/floating_token_oracle215.py --compiler /path/to/dur-next`.
It runs the checker with no toolchain in PATH and does not infer a stable
floating-point rule from a successful probe.
