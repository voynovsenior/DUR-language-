# Declared assignment contexts: partial ordinary profile

### `DUR-NUMCTX-LOCAL`

Direct assignment into a declared numeric local takes the exact declared
numeric literal context, including a complete fixed-array literal. Lexical
shadows replace the previous context. Direct arithmetic literal operands use that context; typed values and their
results are not implicitly converted at assignment. The normal checker enforces
mutability and exact type equality.

### `DUR-NUMCTX-REF`

A direct mutable numeric referent supplies the exact numeric literal context
for its assignment. A shared reference is not writable. Loan conflicts and
source provenance remain independent of literal interpretation.

### `DUR-NUMCTX-EXPRESSION`

An explicitly typed ordinary numeric initializer, direct assignment, mutable
scalar dereference write, or return supplies a context for its direct
arithmetic literal operands, including parenthesized subexpressions. It
does not implicitly convert names, function results, call arguments, or
indexes. Unsigned literal contexts reject a negative sign. Binary32
decimal tokens round directly to binary32. Checked arithmetic remains
checked at the destination width.

An explicitly typed, whole fixed-array initializer or assignment supplies
the same context separately to each literal-containing element expression.
Grouping parentheses around the entire literal preserve that context and
still count toward the normal expression nesting limit. They do not turn
an index or other projection into an array literal. All elements evaluate
in source order before an indexing operation.

### `DUR-NUMCTX-INDEXEDSTORE`

A direct indexed write to an explicitly typed local fixed numeric array
supplies the element width to its right-hand literal operands, for simple
and compound assignment alike. Its index is still an int and receives no
element context. Bounds are checked before evaluating the right-hand side.
The existing checked arithmetic of a compound write uses the element's
width. This does not infer a new width for stored values, record field
paths or arrays declared with `auto`.
