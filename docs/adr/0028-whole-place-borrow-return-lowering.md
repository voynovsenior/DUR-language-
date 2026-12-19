# ADR 0028: lower whole-place borrow returns without extending temporary host loans

**Status:** implementation correction, not a change to the DUR borrowing rules.

A returned loan under ADR 0018 or 0025 has one explicit origin. The frontend
already proves that the result refers to exactly that parameter's whole object
and has the declared access kind. It does not allow returning a field, an
arbitrary offset, or a reference to a different object.

Rust sometimes infers that a reborrow inside a conditional or loop must be
held for the full input lifetime when that reborrow is returned from one
path. This can make a correct DUR program fail native compilation even if
the DUR checker accepted it.

The emitter keeps the input reference in a compiler-only parameter binding
and exposes a local borrow to the DUR body. On a reference return, it first
evaluates the original expression once; calls, mutations and traps remain
observable in their original order. After the temporary borrow ends, it
returns the original parameter reference with the declared access kind.
Lexical shadowing cannot change the compiler-only binding. No unsafe Rust,
pointer casts, or longer-lived temporary aliases are introduced.

This lowering requires the checked identity of a **whole named place**.
Do not reuse it for projected references, subranges, or multi-origin returns
without a separate specification and implementation. Unrelated borrowed
parameters do not become tied to the result.

Regression: `examples/byte-loop-return214.dur` exercises the loop, mutable
alias, a shadowed input name, a side-effecting return expression, and a
shared return from an exclusive parameter.
