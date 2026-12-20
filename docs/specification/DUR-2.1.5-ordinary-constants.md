# Partial ordinary scalar constant specification

### `DUR-CONST-INTEGER`

A declared scalar integer constant retains its width. Evaluated operations
obey checked integer runtime semantics; mixed typed operands do not implicitly
convert. Shift limits and the signed minimum division and remainder cases
are checked in the width of the declared operand.

### `DUR-CONST-FLOAT`

Finite binary32 and binary64 constants are evaluated at their own width.
Positive and negative zero compare equal. Non-finite evaluated results are
diagnosed, as are zero divisors. A short-circuited operand is checked without
evaluating arithmetic that would otherwise trap. Unsupported operators fail
even in an inactive operand.

### `DUR-CONST-CHAR`

Declared character constants have exact Unicode scalar values. Equality
compares scalar identity, not case or normalization. Character ordering and
numeric arithmetic are not admitted. No general compile-time functions,
conversion rules, or deterministic type admission are defined by this draft.
