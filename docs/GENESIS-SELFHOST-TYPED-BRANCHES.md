# Self-hosting milestone: selected typed conditional branches

This separate DUR-written frontend and inspector extends the Phase45
immutable typed binding grammar with one terminal conditional:

    declaration* if "(" expression ")" "{" return expression ";" "}"
        else "{" return expression ";" "}"

Plain terminal return remains supported in this profile. Declarations are
the prior int/Bool immutable bindings; expression syntax and checked
arithmetic/comparison typing are unchanged. Only a single outer if/else is
admitted, no nested conditions, branch-local declarations, assignment,
loops, calls or short-circuit logical operators. Both branches must return
the same type. The condition must be Bool. A full syntax and type check
of both branches precedes any arithmetic evaluation, so a syntax/type
error in an unselected arm still rejects the program.

TYPED-BRANCH-IR-v1 retains typed stack/slot pairs and adds three reserved-zero
structural markers: 16 IF_BOOL, 17 ELSE, and 18 END_IF (typed report specifies
I64 or BOOL). The validator requires one Bool on IF, exactly one expression
value in each arm, matching result types, valid ordering of the markers,
and a unique final RETURN. No binding may occur in either arm. A direct IR
without branches can return normally. A valid branch is evaluated by first
folding declarations and condition once, then evaluating only the selected
region and preserving its result at END_IF. Unselected arithmetic never
runs. Overflow in an eager declaration, condition or selected arm reports
the original zero-based failing instruction index; no later computation.

    if (true) {return 42;} else {return 2097152*2097152*2097152;}

Returns RESULT I64 42 because the overflow in the unselected arm is not
evaluated; the same overflowing expression in the selected arm traps.

Bounds: 512 input bytes, eight bindings, 64 total expression tokens,
nine decimal digits per literal, 12 pending operators/parentheses, no
more than 76 IR pairs. The shared lexer retains its 96-token lexical cap.
Native adapter reads fixed source.dur and never writes input or network;
missing authority/file returns -1/-2. This is a separate experimental IR,
not .durir, CIB1/CIB2, DVM, full compiler or native branch code generation.

    dur-next build examples/genesis/selfhost/typed_branch_static.dur ./branch
    python3 tools/genesis/qa/typed_branch_oracle.py ./branch
    dur-next build examples/genesis/selfhost/typed_branch_checks.dur ./checks
    ./checks

Independent oracle uses recursive descent, an independent type stack and
name table, Python bigint evaluation, and slices only the selected branch
after validating the entire IR. Directed probes verify skipped versus
selected overflow. Direct malformed IR tests check the branch markers,
return types and slot lifetime. Negative control deliberately enables
evaluation of the previously skipped region.
