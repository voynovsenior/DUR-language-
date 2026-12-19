# ADR 0096: short-circuit conditions in the DUR3 source compiler

The explicit transaction source accepts `&&`, `||`, `!(condition)`,
grouped conditions, and the leaves `true` and `false` in `if` and
`while`. A leaf may also be a checked signed relation or an integer
expression, with zero false. Relations still have exactly two arithmetic
operands (ADR 0091). `&&` binds tighter than `||`; groups can override
that order. Negation requires parentheses, so write `!(left < right)`
rather than `!left < right`. The expanded grouping grammar applies
when a logical operator or Boolean literal occurs in the condition.

Leaves are checked in source order at compile time, including a leaf
which will never execute. At runtime, `&&` stops on the first false
operand and `||` on the first true operand, in source order. A skipped
operand neither traps nor consumes its own instructions' fuel. The
instructions which route control, including any needed jumps, remain
metered by the unchanged DUR3 tariff. An evaluated operand can still
trap, and both arithmetic and fuel traps roll back all staged state.

Boolean conditions are not first-class values. No new assignment or
return type, slots, host effects, opcodes, or executable format are
introduced. Older accepted integer and relational source has the same
DUR3 output. DUR0/1/2 source syntax is unchanged. The ordinary source
and keyword bounds still apply; condition grouping is limited to 64
levels. Logical chains are flat in the compiler to keep recursion
dependent on nesting, not operand count.

```c
int main(mut int balance, int delta) {
    if (delta != 0 && !(balance / delta < 0)) {
        balance = balance + delta;
    }
    return balance;
}
```

This guarantees source evaluation order and existing single-transaction
rollback only, not a consensus protocol or the stable release.
