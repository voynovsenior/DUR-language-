# ADR 0224: fixed scalar array length in ordinary source

`array_len(a)` is an ordinary fixed scalar array operation returning
`int`. It evaluates its only operand once before returning the
static width. This keeps argument effects, fuel and traps in the same
order as a checked AST evaluation. It does not expose a borrowed
buffer, read files, or change the index rules.

The development-profile word `array_len` is reserved alongside
`array_get` so lexical and module checks cannot treat it as a user
identifier. The ordinary verified IR consumes exactly one array
operand; the Rust renderer and checked-AST lowering call the same
length helper after evaluating it. The deterministic and portable
C ABI subset is not expanded, and no existing stable format changes.
