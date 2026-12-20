# ADR 0210: use one comment boundary implementation in the ordinary frontend

The ordinary body lexer, module/import header reader and layout formatter
must agree about source trivia. A line comment, including a `///`
documentation comment, ends before LF or at EOF. CR alone, Unicode line
separators and apparent source tokens inside a comment do not end it.
A block comment ends at the first next `*/`; inner `/*` text does not nest.
An unclosed block reports its opening slash, as a byte offset. Comment
delimiters inside quoted tokens remain part of those tokens.

The formatter obtains comment ranges from the actual lexer on each
pass, not from a separate approximation of string or comment handling.
It preserves each original comment's bytes and each token's adjacency.
Header and body use the same ASCII identifier-character predicates,
but retain header-specific restrictions and existing path limits.
No documentation generator, syntax extension, keyword changes or
change to the separate portable VM grammars is introduced by this ADR.
