# ADR 0106: immutable ephemeral integer locals in DUR3 source

The explicit transaction source accepts `let int name = expression;`
or `let int64 name = expression;` in a block of the `main` body. A
program can declare at most 64 such locals. This applies to source
declarations, not loop iterations. The type is signed 64-bit integer.

A local is immutable and visible only after its initializer, to the end
of its block and in nested blocks. The initializer refers to the outer
binding if it has the same name; without an outer binding that read is
rejected. Duplicate names in one block are rejected. Shadowing an
outer local or state parameter in a nested scope is allowed; assignment
to the shadowing local is still rejected. It does not update the hidden
state parameter. A local may not reuse a reserved name or a helper name.
`let` is contextual before one of the explicit integer types and remains
a valid identifier elsewhere.

An initializer runs once per dynamic visit of its declaration, even if
the local's value is never used. Each subsequent read refers to the
resulting immutable register (no slot load or fuel surcharge). Expressions
and calls in an initializer retain existing checked evaluation order, VM
fuel, and trap behavior. A declaration inside a loop recomputes on each
iteration reached. Leaving a block, including through break or continue,
does not expose that block's locals.

Existing immutable and mutable parameters still define, in order, the
entire D3S1 snapshot schema. Only mutable parameters may update it. No
new slot, opcode, runtime local memory, or transaction argument format
is introduced. After lowering, the ordinary DUR3 verifier checks
register availability and metered instructions before execution. If an
initializer traps, all prior staged state writes still roll back.

```c
pure int twice(int n) { return n + n; }
int main(mut int balance, int delta) {
    let int amount = twice(delta);
    balance = balance + amount;
    return amount + amount;
}
```

The previous plain `int name` and `mut int name` declaration forms
remain unsupported in DUR3. Old admitted source and other compiler
profiles are unchanged. This is not a consensus or stable release claim.
