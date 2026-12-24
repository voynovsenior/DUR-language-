# Self-hosting milestone: distinct i64 and Bool expressions

The DUR-written checker now has a separate typed-return profile, without
changing earlier immutable-binding/constant/CIB1 programs. It consumes the
shared lexer token spans exactly once. Grammar (left-associative binary
operators, increasing precedence down the productions):

    statement  := "return" equality ";"
    equality   := relation (("==" | "!=") relation)*
    relation   := sum (("<" | "<=" | ">" | ">=") sum)*
    sum        := product (("+" | "-") product)*
    product    := atom ("*" atom)*
    atom       := decimal | "true" | "false" | "(" equality ")"

No coercions: arithmetic and order comparisons require i64 operands;
equality/inequality require the same type (i64 or Bool); comparisons return
Bool. Bool literals are distinct from i64 zero/one. Whole IR is checked
before constant evaluation, so a later incompatible operand rejects the
expression even if an earlier arithmetic subtree would overflow. Invalid
types report the zero-based offending IR instruction index. Syntax errors
report original source byte offsets. Checked arithmetic reports the first
overflow instruction index for well-typed input; no later operation runs.
No logical short-circuit operators, unary operators, variables, declarations,
or arbitrary execution in this profile.

Limits remain 512 bytes, 64 expression tokens, nine decimal digits, 12
pending operators/open parentheses. Typed IR pairs are bounded to 64 and
checked for exact arity, valid opcode and argument, legal types, stack
bounds and one final result. IR report distinguishes PUSH_I64, PUSH_BOOL,
EQ_I64, EQ_BOOL, NE_I64, NE_BOOL and ordered i64 comparison instructions.
The final type is I64 or BOOL. This is not .durir, DVM or a complete frontend.

    return (3+4)*6>=42;
    TYPED-RETURN-IR-v1
    PUSH_I64 3
    PUSH_I64 4
    ADD_I64
    PUSH_I64 6
    MUL_I64
    PUSH_I64 42
    GE_I64
    RESULT BOOL true

Native adapter reads only fixed source.dur and writes no input; missing
authority/file returns -1/-2.

    dur-next build examples/genesis/selfhost/typed_return_static.dur ./typed
    python3 tools/genesis/qa/typed_return_oracle.py ./typed
    dur-next build examples/genesis/selfhost/typed_return_checks.dur ./checks
    ./checks

Independent parser is recursive descent with separate type checking and
Python bigint arithmetic. Tests include mixed-type, precedence, extreme
i64, ordered overflow and exact diagnostic cases.
