# Ordinary explicit uint256 and floating point casts (draft)

### `DUR-U256FLOAT-CAST`

Ordinary checked casts between binary32/64 and uint256 return Result.
A float truncates toward zero and must remain in [0, 2^256).
The host conversion is used only after this check. Conversion to float
must round-trip to the original integer exactly, including at the
binary32 exponent boundary. All other outcomes are OutOfRange rather
than saturation, rounding, or a trap.
