# ADR 0211: one ordinary table of reserved identifier spellings

Use the parser's reserved spellings for semantic binding validation as
well as parsing. Both positions use the same ASCII identifier character
predicates. This keeps the ordinary compile path and checker validation
of constructed ASTs aligned instead of maintaining two word lists.

Preserve three context-sensitive spellings: the parser recognizes the
entry function `main` and constructor paths beginning with `Option` or
`Result`; these are not ordinary binding names. `main` may be defined as
the entry function. Scoped module path identity and exported symbol
checks keep their previous contextual rules. Built-in runtime functions
remain separately checked where the language disallows declaring them.

The draft scalar-core reference lists all protected ordinary spellings.
A test compares its catalog with the actual parser and checker vocabulary.
This does not freeze unrelated grammar, introduce new reserved words, or
make planned features such as `async` available.
