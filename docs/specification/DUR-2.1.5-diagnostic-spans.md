# DUR 2.1.5 draft: checker diagnostic locations

This checker-only tranche records source and package observations in the
same fixture format as conformance. All positions are half-open offsets
in the written file's UTF-8 bytes, not character or UTF-16 counts.

### `DUR-DIAGSPAN-BINDING`

A rejected ordinary local declaration points to its written name.
For a duplicate, the diagnostic points to the second declaration.
Nested scopes still permit ordinary local shadowing.

### `DUR-DIAGSPAN-CONDITION`

A type mismatch in a written condition points to the condition
expression, excluding the enclosing syntax and surrounding trivia.
A more specific error inside the expression retains its own location.

### `DUR-DIAGSPAN-LEXICAL`

A lexical error on one unsupported character covers that character's
complete UTF-8 encoding. Unexpected end of a block is a zero-width
location at the end of the source file.

### `DUR-DIAGSPAN-BORROW`

A reported ownership conflict identifies the conflicting use as primary
and the existing loan as related, in the same file. A clean use of the
loan passes the checker.

### `DUR-DIAGSPAN-ABSENCE`

A failure with no reliable location must not invent one. The invalid
UTF-8 loader and transitive purity checker examples explicitly assert
that the report omits the primary field.
