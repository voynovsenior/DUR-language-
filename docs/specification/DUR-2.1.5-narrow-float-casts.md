# Ordinary explicit narrow integer and float casts (draft)

### `DUR-NFLOAT-CAST`

Ordinary checked casts between float32/64 and int8/16/32 or uint8/16/32
return Result. Conversion to integer truncates toward zero before testing
the target width. Conversion to float rejects any change of integer value
due to rounding. Bounds or exactness failures return OutOfRange and do not
trap or saturate. Neither deterministic admission nor implicit conversion
is added.
