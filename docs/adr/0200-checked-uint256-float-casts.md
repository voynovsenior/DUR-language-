# ADR 0200: checked uint256 and floating point conversions

The ordinary source profile admits checked casts between binary32 or
binary64 and uint256. Float to integer truncates toward zero and considers
only the exact half-open range [0, 2^256). The range guard precedes
conversion, so the pinned library's saturating primitive cannot be
observed at an out-of-range value. The checked reverse conversion succeeds
only when it recovers the original integer exactly.

In particular the largest uint256 does not masquerade as an exact
binary64 value when rounding produces 2^256, and binary32 overflow or
rounding yield OutOfRange. This uses the existing host integer library,
changes no ABI, and does not add floats to deterministic execution.
