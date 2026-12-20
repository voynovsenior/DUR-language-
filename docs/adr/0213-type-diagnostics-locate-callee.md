# ADR 0213: locate a failed call at its written callee

A type-check failure reported while checking an ordinary named call can
identify the written callee in the optional check-JSON primary range.
The half-open UTF-8 byte range starts with the first callee token and
ends with the last callee token, including explicit type arguments or
a qualified name when present. It excludes argument parentheses and
trailing trivia. Linking that name to another symbol does not change
the range. Use the existing source-file and range validity checks.

If evaluation of an argument fails with an already situated type
diagnostic, keep that more specific location instead of highlighting
the enclosing call. Early module link errors, parser errors and
special forms with their own AST nodes are unchanged. The stage, code,
message and human-readable diagnostic stay as before. No new call
semantics, diagnostic recovery or stable-release claim is introduced.
