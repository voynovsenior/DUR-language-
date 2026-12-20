# Boolean match draft conformance

### `DUR-BOOLMATCH-COVER`

A Boolean match requires a bool scrutinee and both values covered exactly
once. Write the two values in either order, or one explicit value followed
by a residual wildcard. Extra, incomplete, duplicate, or unrelated labels
are errors. No integer-to-Boolean conversion or payload binding is implied.

### `DUR-BOOLMATCH-BRANCH`

Evaluate the checked scrutinee once. Enter only the selected branch, which
has its own lexical scope. Scope and ownership joins follow ordinary
conditional rules. This draft uses the existing checked branch semantics
in ordinary and deterministic execution; it does not freeze all matching
rules for the language.
