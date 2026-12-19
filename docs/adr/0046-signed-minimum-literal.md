# ADR 0046: spell the minimum signed 64-bit integer directly

In `int` and `int64` expressions, a unary minus directly followed by a
decimal token of magnitude 9223372036854775808 denotes one constant:
−9223372036854775808. Whitespace and supported comments do not insert an expression
between those tokens. The positive magnitude cannot be used alone. Neither
`-(9223372036854775808)` nor a larger magnitude is in range.

This rule is shared by the native compiler and the portable source profiles.
It does not change DUR0–DUR3 wire encodings or the costs of existing bytecode:
the new spelling lowers to one signed constant instruction. Negating a
computed minimum still traps; arithmetic does not wrap.
