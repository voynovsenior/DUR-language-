# CIB4: prefix unary expressions
A separate experimental typed source frontend, wire codec and native DUR
interpreter extend CIB3's bounded source subset with prefix checked integer
negation (`-`) and Boolean not (`!`). Unary operators bind tighter than binary
operators and associate right-to-left. Both selected and unselected branch
expressions are validated statically; only selected branches execute. Negating
the minimum signed i64 traps at the precise instruction index. CIB4 keeps
CIB3's opcode and operand representation (1..18), adds zero-operand NEG_I64=19
and NOT_BOOL=20, and uses distinct CIB4 magic. CIB3 and CIB2 remain untouched
and are not accepted as CIB4. Same bounded one-terminal-branch language,
eight immutable bindings, 512 source bytes, 64 expression tokens and 76
instructions. Native file inputs remain fixed and read-only with explicit
storage authority. Not a complete compiler, no nested branches, no FFI.
