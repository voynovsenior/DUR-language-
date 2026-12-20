# Ordinary exact-width integer ranges (draft)

### `DUR-INTRANGE-TYPE`

A local `for` range uses its declared integer width. Contextual literal
operands are checked against the same width, including bounds at the signed
minimum and at the full unsigned maximum. Typed locals and calls keep their
types. Non-integer types, out-of-range literals, and implicit conversions
are rejected. This rule does not widen deterministic, provider, or C ABI
type admission.

### `DUR-INTRANGE-ORDER`

Evaluate both bounds once, from left to right, before entering the iteration
scope. Iterate over the ascending half-open interval. A reversed or empty
interval has no iterations. The iterator binding is immutable and local
to the body; continuing cannot repeat an element. The internal cursor is
advanced only when less than the end, preserving the original integer
width without going beyond a maximum endpoint.
