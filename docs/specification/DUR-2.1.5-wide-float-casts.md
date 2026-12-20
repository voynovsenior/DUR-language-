# Ordinary explicit 128-bit integer and float casts (draft)

### `DUR-WFLOAT-CAST`

Ordinary checked casts between binary32/64 and int128 or uint128 return
Result. A float truncates toward zero before a non-saturating range check
with the exact exclusive upper bound 2^127 or 2^128. An integer may be
represented as a floating value only when a checked conversion back to
the original width produces the same integer. Failure yields OutOfRange.
Neither implicit conversions nor deterministic and foreign ABI admission
are added.
