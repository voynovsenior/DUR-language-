# ADR 0218: canonical decimal text for ordinary wide integers

The hosted ordinary library adds `int128_to_decimal_text`,
`uint128_to_decimal_text` and `uint256_to_decimal_text` and matching
`try_decimal_text_to_int128`, `try_decimal_text_to_uint128`,
`try_decimal_text_to_uint256`. Each formatter accepts its exact scalar
type and emits its shortest ASCII decimal spelling. Each parser accepts
one string and returns an `Option` containing the exact target type.

Zero is `0`; other unsigned values have the spelling `[1-9][0-9]*`.
Only the signed parser admits an initial ASCII minus for nonzero
magnitude. Maximum digit counts, excluding the sign, are 39 for either
128-bit type and 78 for uint256. In-range checking uses the existing
pinned integer implementations. Inputs outside the interval, plus signs,
negative zero, leading zeroes, whitespace, alternative bases, points,
exponents and Unicode digits are rejected without truncation. Lexical
checks do not allocate; parsing does not allocate a new arena entry.
Formatting creates one ordinary text value.

The int64 and uint64 contracts do not change. These functions are pure
hosted value operations, without new authority, deterministic VM
admission, C ABI changes or an interchange protocol change.
