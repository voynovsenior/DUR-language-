# ADR 0139: ordinary native Unicode characters

A character literal encloses one Unicode scalar in single quotes. The
parser decodes direct UTF-8 and the bounded Unicode escapes shared with
strings, plus escaped single-quote syntax. It rejects empty, compound,
unclosed or invalid scalars without normalization. The ordinary native
type is a distinct, immutable 32-bit Unicode scalar value, not a byte
or an integer. It is copyable and supports exact same-type equality.
`char_code_point(c)` explicitly maps the scalar value to an int.

The type can appear in the existing fixed arrays, copy records and
standard sum payloads. The verified native graph checks its type and
emits the exact Rust char; checked AST has the same behavior. There
is no implicit conversion, arithmetic, foreign C layout or new
deterministic-source admission, and the portable VM is unchanged.
