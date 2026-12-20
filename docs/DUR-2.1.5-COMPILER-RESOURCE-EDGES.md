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
The ten-second timeout is a test deadline, not a release budget. Recorded
wall times are observations. Linux also records total child CPU time and
the largest child peak RSS for the series, including process startup.
These twenty-five cases do not prove whole-profile
worst-case resource use and do not close a stable release gate.
