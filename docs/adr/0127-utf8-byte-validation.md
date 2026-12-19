# ADR 0127: test a byte value for well-formed UTF-8

The native standard library provides the pure predicate
`bytes_is_utf8(Bytes) -> bool`. It returns true exactly when the entire
input is a well-formed UTF-8 encoding of Unicode scalar values. Empty
input, embedded NUL, a BOM and noncharacters are valid. Invalid input
returns false, including overlong sequences, isolated continuations,
truncation, encoded surrogates and values above U+10FFFF.

This permits callers to guard the existing strict `bytes_to_utf8`
conversion. Validation borrows the existing bounded (at most 1 MiB)
byte payload for one scan and allocates no arena handle. Its result is
independent of locale, normalization and byte order.
