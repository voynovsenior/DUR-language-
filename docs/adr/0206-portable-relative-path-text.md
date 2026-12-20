# ADR 0206: portable relative path text in the ordinary host profile

`portable_path_valid(string) -> bool` admits a relative UTF-8 string of
1–256 bytes containing 1–8 slash-separated components. Each component
uses the existing flat storage key grammar: 1–64 lowercase ASCII letters,
digits, dots, underscores or hyphens, beginning and ending with a letter
or digit, no consecutive dots, and no Windows device stem. Empty components,
absolute forms, backslash, colon, non-ASCII and dot traversal are rejected.
No byte is rewritten, lowercased or normalized.

`try_portable_path_join(string, string) -> Option<string>` accepts two
admitted relative paths and returns their exact concatenation with one slash
if the combined byte and component boundaries are also admitted.
`try_portable_path_parent(string)` and `try_portable_path_leaf(string)`
return the exact parent and final component respectively; an admitted
one-component path has no parent. Malformed input produces `None` with
no result allocation. The existing text work budget applies to inspected
bounded bytes, and successful results use the normal text arena budget.

These are string operations, not OS path validation or filesystem access.
They cannot resolve links, inspect paths, acquire authority or widen the
flat storage key namespace. They are allowed in pure ordinary host functions
and excluded from deterministic source profiles.
