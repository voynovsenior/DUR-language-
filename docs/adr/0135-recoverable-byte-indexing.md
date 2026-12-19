# ADR 0135: recoverable byte indexing and slicing

The hosted standard library complements the existing trapping
`bytes_get` and `bytes_slice` with `try_bytes_get` and
`try_bytes_slice`. The results are `IntResult` and `BytesResult`:
a valid value has status zero, invalid signed byte coordinates have
`INVALID_INPUT` without creating an arena value. Returned bytes are the
original byte sequence, not UTF-8 scalar coordinates, and no decoding
or normalization occurs. A slice copies only its successful interval.
The usual shared resource quotas still apply to successful allocation.

These are pure value operations and do not introduce host capabilities
or change the restricted deterministic-native profile. The matching
portable-text draft rule provides both ordinary checking and a real
hosted execution example.
