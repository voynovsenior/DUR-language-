# ADR 0129: checked integer literal bases in DUR Next

The source forms from LANGUAGE.md are admitted by the DUR Next lexer:
decimal and lower-case radix prefixes for binary, octal and hexadecimal.
Each separator is exactly one underscore between two valid digits of the
selected radix. A token never silently stops before an invalid radix digit
or attached identifier suffix. EOF after a prefix is a missing-digit error.

All four spellings lower to the same signed i64 literal representation,
with an out-of-range magnitude accepted only as the existing direct unary
minus case for i64::MIN. Lexing validates the token before accumulating its
bounded value, without allocating a temporary string. Diagnostics retain
byte offsets, including after UTF-8 comments. No new numeric type or implicit
conversion is added.

This change covers ordinary and restricted deterministic *native* DUR Next
source paths, which share a parser. It does not change the separate
DUR0/1/2/3 source parser, bytecode, hosted float grammar or textual codecs.
The draft scalar-core rule `DUR-SCALAR-BASES` has ordinary acceptance,
runtime and rejection fixtures; this ADR is not stable approval.
