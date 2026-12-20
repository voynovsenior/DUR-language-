# ADR 0199: checked 128-bit integer and floating point conversions

The ordinary source profile admits checked casts between binary32 or
binary64 and int128 or uint128. Float to integer truncates toward zero
and requires a result in the target range. The lower bound is inclusive;
the upper bound is exclusive and is calculated as an exact power of two,
not by converting a maximum integer that might round out of range.

Integer to float is allowed only if converting back with the same checked
width yields the original value. In particular int128::MAX rounding up
to 2^127 and uint128::MAX rounding up or overflowing in binary32 must
return OutOfRange. No integer cast may silently saturate. Negative
fractions that truncate to zero are in range for unsigned conversion.
Uint256, deterministic admission and foreign ABI coverage are unchanged.
