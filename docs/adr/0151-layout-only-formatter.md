# ADR 0151 — Layout-only formatting with a lexical equivalence check

Status: 2.1.5 development; not a stable conformance claim.

`dur-next fmt FILE.dur` prints a conservative layout-only form. It indents
source lines with four spaces per unmatched block brace, dedents a prefix
of closing braces, removes trailing spaces and tabs outside comments, and
leaves existing line endings and EOF termination unchanged. Multiline
comment interiors, all comment bytes, raw literal spellings and intra-line
spacing remain untouched. `dur-next fmt --check FILE.dur` succeeds only
if the file is already in this form. Neither operation overwrites files.

Re-lex the result and require identical raw token spellings, identical
token adjacency (important for shift and punctuator parsing), and
identical comment bytes before emitting anything. The formatter rejects
invalid lexical input, excessive nesting and sources that would exceed
the compiler source-byte limit after formatting. It is not a semantic
stability checker or a complete style policy.
