# Self-hosting milestone: shared token scanner and return-expression parser

The Phase37 lexer is now shared by the standalone lexical-report program and
the Phase40 return pipeline. Its implementation in lexer_tokens.dur produces
IntVec triples (kind, first byte, exclusive end byte), including EOF. It
preserves the original 4096-byte ASCII, 96-token lexical limits and all token
and error classifications. A refusal is a single negative-kind triple; no
partial token list is exposed. The old runnable lexer.dur retains the original
output protocol and fixed source.dur authority adapter, now calling the
shared module's scan and render functions. Phase39 return_parser.dur remains
unchanged.

return_pipeline.dur scans the same immutable bytes once, then consumes those
triples. Keyword and decimal values use their validated source spans; it
does not tokenize again. It accepts a single return of binary +, -, * with
decimal operands and parentheses as in the Phase39 parser, additionally
accepting the Phase37 lexer's comments. Reports postfix, not executed values.
Bounds: 512 input bytes before scanning; 64 expression tokens, 12 pending
operators/open parentheses, and at most nine digits per literal. Lexer
refusals retain their reason and byte position. Syntax refusals name the
offending byte; parser resource refusals name the limit. No partial postfix
is exposed. No arbitrary path/network/input writes; no fixture execution.
Neither parser supports declarations, variables, unary operators or complete
programs. This is not a self-hosted compiler.

    dur-next build examples/genesis/selfhost/lexer.dur ./lexer
    python3 tools/genesis/qa/selfhost_lexer_oracle.py path/to/dur-next --existing-binary ./lexer --boundary-sweep
    dur-next build examples/genesis/selfhost/return_pipeline.dur ./return-pipeline
    python3 tools/genesis/qa/return_pipeline_oracle.py ./return-pipeline

The independent lexical regex oracle produces source spans and the pipeline
oracle feeds the independently extracted token text to a recursive-descent
parser, not the implementation's operator stack. Includes comment-boundary,
token fusion, compound operator, resource and authority tests.
