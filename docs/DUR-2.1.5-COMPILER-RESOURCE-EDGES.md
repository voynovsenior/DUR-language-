# Selected compile-only development resource edges

The development runner check_resources215.py uses the real CLI and
an empty tools path. It checks acceptance at 65,536 bytes per file,
10,000 tokens, 63 nested blocks, 16 linked import levels, expression
tree height 64, 63 nested expression groups, 64 loaded project source
files, 128 import declarations per file and 1,048,576 combined project bytes. Each companion witness is
exactly one step over the corresponding limit and must produce the
intended diagnostic. The project size pair keeps every individual file
within its separate limit. The two expression errors identify the first
offending operator or inner token. A balanced 1,023-node tree passes
because its height is 10: neither limit is the total number of AST nodes.
Three additional pairs check the same source-byte, token-count and
direct-import edges with multibyte comments and syntax-like trivia.
The two token/declaration errors must identify the exact first byte
beyond their respective counts. The fixtures are validated independently
of compiler output to ensure their intended counts.
Five further pairs separate syntax list limits from semantic layout
limits: 32 record fields, 32 enum variants, 8 enum payload types, 8
tuple literal items, and 256 transitive scalar cells in nested records.
Each pair changes only one count and stays below the other budgets.
Parser rejections locate the first excess token even with multibyte
leading comments. Semantic rejections retain their type stage and code
rather than inventing a source location.

Eight array witnesses distinguish the length in a type declaration from the
number of expressions in a literal. For both, 1 and 64 pass; 0 and 65
fail. Literal probes keep their declared width valid. Each rejection checks
the byte position of the offending length, empty bracket, or 65th item.

Four record-layout witnesses check eight acyclic record levels (accepted) and
nine (rejected) while holding the number of leaf scalar cells at one. Both
parent-first and child-first dependency walks must enforce the same limit.

The ten-second timeout is a test deadline, not a release budget. Recorded
wall times are observations. Linux also records total child CPU time and
the largest child peak RSS for the series, including process startup.
These forty-seven cases do not prove whole-profile
worst-case resource use and do not close a stable release gate.
