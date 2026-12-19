# ADR 0126: immutable typed Boolean locals for DUR3 conditions

The explicit transaction source accepts `let bool name = initializer;`
in the main body. The initializer may be `true`, `false`, a visible
Boolean local, a signed integer comparison under ADR 0091, parentheses
around one of these, or its explicit `!(initializer)` negation.
`&&` and `||` are deliberately not admitted inside a value initializer.
They remain short-circuit operators in `if` and `while`, including when
a leaf refers to a cached Boolean local. There is no eager fallback.

A Boolean local is immutable and lexical, like the integer locals of
ADR 0106. Its value is initialized once per dynamic visit of the
declaration. It is available only as a Boolean initializer alias
or a complete condition leaf. A Boolean cannot be an integer operand,
relation operand, helper argument, assignment value, return value, or
state parameter. Conversely, an integer is never implicitly promoted
to a Boolean initializer: use an explicit comparison such as `x != 0`.
The shared limit remains 64 local declarations, not loop iterations.

The compiler lowers a Boolean value to a register containing exactly
zero or one. A comparison evaluates its two integer operands left to
right. Split each operand into signed quotient and residue by two.
The quotient difference fits `[-i64::MAX,i64::MAX]`; the residue
difference fits `[-2,2]`. Thus negating either difference cannot
overflow. For either difference `d`, normalize the existing signed
parity test into 0/1 nonnegative flags for `d` and `-d`. Their product
is the equality bit; one minus the former is the less-than bit.
Combine high and low bits lexicographically with checked arithmetic.
Both source arithmetic and all emitted instructions retain existing
fuel costs. A trap in an evaluated initializer rolls back the transaction.
Cached aliases use their existing register, not a second evaluation.

```c
int main(mut int balance, int delta) {
    let bool permitted = delta > 0;
    if (permitted && balance >= 0) {
        balance = balance + delta;
    }
    return balance;
}
```

This needs no scratch slot, state schema change, new opcode, new VM
register format, or change to prior source bytecode. The original DUR3
verifier still checks register definitions along all paths. This is
not a general first-class Boolean type or a consensus/release claim.
