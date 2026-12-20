# Ordinary explicit unsigned64 floating point casts (draft)

### `DUR-UFLOAT-CAST`

Checked conversions between uint64 and binary32/binary64 use
`Result<T,CastError>`. Conversion to uint64 discards the fraction
toward zero and requires a finite, nonnegative integer strictly below
2^64. Conversion from uint64 requires an exactly representable result in
the requested floating point format. Failure returns OutOfRange rather
than trapping or saturating. There is no implicit conversion or new
deterministic-profile or FFI admission.
