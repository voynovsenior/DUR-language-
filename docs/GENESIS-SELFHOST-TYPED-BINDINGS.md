# Self-hosting milestone: distinct typed immutable local bindings

Phase45 merges the prior bounded immutable-binding grammar and Bool/i64
expression profile into a separate DUR-written frontend and inspector.
Earlier source commands, immutable integer and typed-return profiles,
and CIB1 are unchanged.

    block := declaration* "return" equality ";"
    declaration := ("int" | "bool") name "=" equality ";"
    equality := relation (("==" | "!=") relation)*
    relation := sum (("<" | "<=" | ">" | ">=") sum)*
    sum := product (("+" | "-") product)*
    product := atom ("*" atom)*
    atom := decimal | "true" | "false" | earlier_name | "(" equality ")"

Slots are immutable and sequential, no shadowing, no forward or self
references. Name resolution uses shared lexer spans, with exact source-byte
diagnostics and no re-lexing. The complete initializer must type-check
against its declared type. No coercions: i64 arithmetic and order comparison
only; same-type equality/inequality for i64 or Bool. Return type is inferred.
The entire typed IR validates before folding; no earlier arithmetic trap
can hide a later static type error. Type errors identify the zero-based
instruction index; well-typed overflow reports the first failing
instruction index and no later execution. Input fixture is never executed
as general code.

TYPED-BIND-IR-v1 shows PUSH_I64/PUSH_BOOL, explicit LOAD_I64/LOAD_BOOL,
BIND_I64/BIND_BOOL, typed arithmetic/comparison and RETURN_I64/RETURN_BOOL.
Structural validation checks pair lengths, opcodes, immediate values,
stack bounds, legal types, sequential slots, prior initialization, and
exactly one final return. Checked i64 arithmetic uses Phase41 formulas.
No assignment, scopes, branches, user functions, unary/short-circuit
operators, full .durir, DVM, or general compiler bootstrap claimed.

Bounds: 512 input bytes, eight bindings, 64 expression tokens, nine
decimal digits, 12 pending operators/parentheses. Example:

    int count=42; bool good=count>=40; bool other=good==true; return other;

Produces typed LOAD_I64/BIND_BOOL/LOAD_BOOL and RESULT BOOL true.

Native adapter reads only fixed source.dur, never writes input, with
-1/-2 for missing read authority/file.

    dur-next build examples/genesis/selfhost/typed_binding_static.dur ./typed-bind
    python3 tools/genesis/qa/typed_binding_oracle.py ./typed-bind
    dur-next build examples/genesis/selfhost/typed_binding_checks.dur ./checks
    ./checks

The independent oracle uses regex lexical spans, recursive descent, an
independent name/type table, Python bigint evaluation, type-directed positive
generation, mixed-type negative cases, numeric extremes and exact diagnostic
comparison. Separate native malformed IR tests cover typed-slot misuse.
