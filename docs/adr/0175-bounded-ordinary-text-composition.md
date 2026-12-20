# ADR 0175: ordinary UTF-8 text composition and scalar lookup

Ordinary Text values can be concatenated and checked for prefix, suffix and
exact substring equality. A successful text_find result is a zero-based
Unicode scalar offset, not a byte or grapheme offset. The empty pattern
matches at zero. These operations do not change normalization or case.
Concatenation preserves the existing runtime arena and one-MiB value
bounds. A cumulative thread-local composition budget bounds aggregate
operand bytes presented to the new operations; this is not a wall-clock
bound or an extension to deterministic language execution.
