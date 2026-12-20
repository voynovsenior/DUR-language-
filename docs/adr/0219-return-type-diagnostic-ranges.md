# ADR 0219: locate return-contract failures in the original source

An ordinary type diagnostic for a mismatched return value highlights the
written expression, including enclosing parentheses, without trailing
trivia or the semicolon. For a bare return with a missing required value
it highlights the `return` keyword. The same range is used if a void or
never procedure violates its return contract. An error encountered while
checking the returned expression still keeps its original, more specific
diagnostic instead.

The range is optional, uses half-open original UTF-8 bytes, and is not
invented for a generated return. The stage, code, wording, type checks,
control flow and generated code are unchanged.
