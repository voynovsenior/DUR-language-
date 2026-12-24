# Self-hosting milestone: constant-only typed IR and static inspection

A DUR-written pipeline now lowers the Phase40 token stream to typed instruction
pairs instead of building a postfix string directly. The prior lexer and
standalone parser remain unchanged. The Phase40 return pipeline renders the
new pairs back to exactly its original report. The new return_static command
prints a deterministic small human-readable CONST-IR-v1 i64 profile:

    return (3+4)*6;
    CONST-IR-v1 i64
    PUSH_I64 3
    PUSH_I64 4
    ADD_I64
    PUSH_I64 6
    MUL_I64
    RESULT 42

This is **not** Genesis .durir and not a general executable representation.
Pairs are (opcode, value), with opcodes 1=nonnegative i64 literal (at most
nine digits), 2=checked add, 3=checked subtract, 4=checked multiply. Binary
op operands are reserved zero. Fixed input grammar and bounds remain those
of Phase40. The inspector first validates the entire pair sequence: even
length 2..128, supported opcode/value, sufficient stack depth, single final
value. Then it folds only integer constants in postfix order using explicit
pre-operation i64 overflow bounds. The first overflow reports TRAP overflow
and its zero-based instruction index; no later computation is performed.
The report includes the validated IR even on arithmetic overflow. Invalid
syntax or lexical input does not produce partial IR. No source fixture is
compiled as a program or executed, no arbitrary path/network/storage writes.

    dur-next build examples/genesis/selfhost/return_static.dur ./return-static
    python3 tools/genesis/qa/return_static_oracle.py ./return-static
    dur-next build examples/genesis/selfhost/return_ir_checks.dur ./ir-checks
    ./ir-checks

Independent oracle uses lexical regex spans, recursive descent, Python bigint
arithmetic and exact i64 bounds, and compares entire IR and first-trap index.
Separate DUR direct checks reject malformed intermediate representations.
No variables, general type inference, native code generation, formal proof,
or self-hosted compiler is claimed.
