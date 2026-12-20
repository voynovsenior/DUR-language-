# Partial ordinary scalar constant specification

### `DUR-CONST-INTEGER`

A declared scalar integer constant retains its width. Evaluated operations
obey checked integer runtime semantics; mixed typed operands do not implicitly
convert. Standalone arithmetic and bitwise literals use an explicit
initializer's declared numeric width, including inside grouping. Shift limits and the signed minimum division and remainder cases
are checked in the width of the declared operand.

### `DUR-CONST-FLOAT`

Finite binary32 and binary64 constants are evaluated at their own width.
Decimal operands in a binary32 numeric context are converted directly from
their token spelling, never through an already rounded binary64 value.
Positive and negative zero compare equal. Non-finite evaluated results are
diagnosed, as are zero divisors. A short-circuited operand is checked without
evaluating arithmetic that would otherwise trap. Unsupported operators fail
even in an inactive operand.

### `DUR-CONST-CHAR`

Declared character constants have exact Unicode scalar values. Equality
compares scalar identity, not case or normalization. Character ordering and
numeric arithmetic are not admitted. No general compile-time functions,
conversion rules, or deterministic type admission are defined by this draft.

### `DUR-CONST-INFER`

A local `const auto` infers the resulting exact scalar type before
introducing the new immutable name. Unconstrained integer and floating
literals use int and float64. Values derived from typed constants retain
their types, with no implicit numeric conversion. Inference still requires
a constant initializer, with the same scope and trap rules.
