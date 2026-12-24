# Self-hosting milestone: immutable local i64 bindings

Phase43 introduces an independent, DUR-written bounded statement parser,
name resolver, typed lowering, and static inspector. Existing constant
parsers, CIB1 and their commands remain unchanged. Supported grammar:

    block     := declaration* "return" expression ";"
    declaration := "int" name "=" expression ";"
    expression := term (("+" | "-") term)*
    term       := atom ("*" atom)*
    atom       := decimal | previously_declared_name | "(" expression ")"

No wrapper function, assignment, mutable binding, forward or self-reference,
shadowing, scopes, branches, external function calls or general type inference.
Names are case-sensitive tokens from the shared Phase40 lexer, preserving
its comments and lexical diagnostics. Limits: 512 input bytes, at most eight
bindings, 64 total expression tokens, nine decimal digits, 12 pending
operators and parentheses. Duplicate and unknown names have exact source-byte
diagnostics. The parser sees the shared token spans once. It binds a name only
after parsing its complete initializer, and rejects trailing source after
one final return.

The explicit BIND-IR-v1 i64 profile uses (opcode,arg) pairs: PUSH_I64 literal,
ADD/SUB/MUL_I64 with reserved zero, LOAD_I64 existing slot, BIND_I64 next slot,
RETURN_I64 reserved zero. Slots are sequential and immutable; load cannot
precede binding. The inspector checks the entire IR before folding any
arithmetic: pair length, op/arg, depth, bound slot count, and unique last
return. Its constant evaluation checks i64 arithmetic using the same
pre-operation bound formulas as Phase41. It reports exact first overflow
instruction and no later computation. The profile is not .durir, DVM,
a full frontend, or arbitrary source execution.

    int x=20; int y=x+1; return y*2;

The typed report includes PUSH_I64 20, BIND_I64 0, LOAD_I64 0,
PUSH_I64 1, ADD_I64, BIND_I64 1, LOAD_I64 1, PUSH_I64 2, MUL_I64,
RETURN_I64, RESULT 42. The native adapter reads only fixed source.dur and
never writes inputs or uses network. Missing read authority/file returns
-1/-2.

    dur-next build examples/genesis/selfhost/binding_static.dur ./binding
    python3 tools/genesis/qa/binding_static_oracle.py ./binding
    dur-next build examples/genesis/selfhost/binding_ir_checks.dur ./checks
    ./checks

Independent oracle uses regex lexical spans, recursive descent, independent
name table, Python bigint arithmetic, exact report and diagnostic comparison.
Native direct typed IR tests check malformed structures and slot ownership.
