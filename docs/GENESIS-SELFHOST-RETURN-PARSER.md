# Self-hosting milestone: bounded return-statement parser

This is real DUR Next source compiled to a native host by the Rust bootstrap.
It parses one statement, not an entire DUR program, and neither calls the Rust
parser on its dynamic input nor executes the statement. It reads raw bytes
directly; it does not yet consume the previous lexer's token report.

    statement := "return" expr ";"
    expr      := term (("+" | "-") term)*
    term      := atom ("*" atom)*
    atom      := decimal | "(" expr ")"

Whitespace is ASCII 9..13 or 32. A decimal may not immediately follow the
keyword (a token boundary is required). Decimal has 1..9 digits; leading zeros
normalize in the output. The stack-based DUR parser produces postfix with
left associativity and precedence, e.g. return 8-4-2*3; yields
POSTFIX 8 4 - 2 3 * -. No evaluation or numerical overflow inference occurs.
Rejects all other statement forms, unary operators, identifiers, comments,
non-ASCII, and trailing data. Bounds: at most 512 input bytes, 64 expression
tokens, 12 pending operators/open parentheses on a base-5-encoded stack.
No dynamic source becomes executable. Syntax errors return ERR followed by
a zero-based byte position. Resource refusals name the exhausted limit.
The outer native program appends its existing result line (0). Missing read
authority/file yields -1/-2. No input write, network, or arbitrary path.

    dur-next check examples/genesis/selfhost/return_parser.dur
    dur-next build examples/genesis/selfhost/return_parser.dur ./return-parser
    python3 tools/genesis/qa/return_parser_oracle.py ./return-parser

The Python oracle uses recursive descent (not the operator stack) to compute
expected postfix structure. Testing includes invalid bytes, resource and
authority checks. It is not a proof, complete parser, or self-hosted compiler.
