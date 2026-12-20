# ADR 0190: canonical decimal unsigned 64-bit text

`uint64_to_decimal_text` returns the usual base-10 encoding of the exact
unsigned value, without a sign, leading zeroes, or whitespace.
`try_decimal_text_to_uint64` accepts exactly ASCII `0` or one to twenty
ASCII digits beginning nonzero, and returns `Some` only if they fit in
uint64. Overflow and all noncanonical forms return `None` with no allocation
or effects. A too-long input is rejected before walking its bytes. The
existing signed encoding and all deterministic or wire-profile types stay
unchanged.
