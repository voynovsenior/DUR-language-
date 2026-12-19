# ADR 0132: exclusive integer range loops in DUR Next

The source form is `for (int i in start..end) { ... }`, also accepting
the `int64` alias. Bounds are signed integers, evaluated exactly once
left to right in the outer scope. The body sees an immutable integer
binding for each value in the ascending half-open range; equal or
descending ranges are empty.

The frontend lowers to an ordinary block with two hygienic temporaries
followed by `while (cursor < end)`. Each iteration binds the named value
and advances the private cursor before the source body, so `continue`
and `break` use the existing checked control-flow and ownership rules.
The strict comparison proves advance cannot overflow. The synthesized
block, locals and statements participate in existing metering and local
slot bounds; exact fuel is the same as the spelled-out scalar loop.
The source cannot name either synthetic local. The lexer treats `..`
as a distinct token, including next to a decimal or prefixed integer.
No new instructions or cost rules are introduced in the portable VM.
