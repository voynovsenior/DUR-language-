# ADR 0202: recoverable hosted Unicode conversions

`try_bytes_to_utf8(Bytes) -> Option<string>` validates the complete UTF-8
payload, returning `Some` of the exact text on success and `None` on malformed
UTF-8. It accepts empty input and valid NUL, BOM and noncharacters. It does
not strip, replace or normalize anything. No arena value is allocated for
invalid input; success creates one ordinary text value, subject to existing
size and arena limits. The strict `bytes_to_utf8` retains its existing
malformed-input trap and message, using the same conversion.

`try_code_point_to_text(int) -> Option<string>` returns exactly one Unicode
scalar encoded as a string, without normalization. Negative values, the
surrogate range U+D800..U+DFFF, and values greater than U+10FFFF return
`None`, before allocating an arena value. It is the inverse of
`try_text_scalar_at(text, 0)` for a one-scalar string.

These are pure ordinary-host value operations. They add no host authority,
aren't admitted in the deterministic scalar profile and do not alter the
C ABI, bytecode, or existing resource limits.
