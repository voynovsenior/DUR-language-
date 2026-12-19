# ADR 0130: bounded Unicode scalar escapes in DUR Next strings

For the Unicode scalar escape required by the source specification, choose
backslash-`u` followed by a braced sequence of one to six ASCII hex digits.
Accept both cases and leading zeroes; reject surrogates, values above
U+10FFFF, underscores, empty braces, missing braces, and a seventh digit.
The source is still validated as UTF-8 before lexing. The diagnostic offset
addresses an original UTF-8 byte; a non-scalar value points to its first
digit. The string contains the exact scalar, without normalization.
Escaped NUL, backslash, and quote are data; the decoded result is not
re-lexed. Regular short escapes retain their previous semantics.

The same bounded decoder serves lexical validation and conversion to
the hosted string value. Character literals, additional string syntaxes,
and separate bytecode source profiles are outside this change.
