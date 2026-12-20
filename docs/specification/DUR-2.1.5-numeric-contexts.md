# Declared assignment contexts: partial ordinary profile

### `DUR-NUMCTX-LOCAL`

Direct assignment into a declared numeric local takes the exact declared
numeric literal context, including a complete fixed-array literal. Lexical
shadows replace the previous context. Expressions and typed values do not
acquire an implicit conversion at assignment. The normal checker enforces
mutability and exact type equality.

### `DUR-NUMCTX-REF`

A direct mutable numeric referent supplies the exact numeric literal context
for its assignment. A shared reference is not writable. Loan conflicts and
source provenance remain independent of literal interpretation.
