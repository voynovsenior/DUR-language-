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
