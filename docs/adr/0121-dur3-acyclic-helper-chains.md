# ADR 0121: bounded acyclic pure helper chains in DUR3

This extends ADR 0101. Pure integer helpers may call other declared
pure integer helpers in their single return expression. Forward
references are allowed because the compiler checks the complete
set of signatures before lowering. Every body, argument count and
callee must be checked, even if the helper is not used. Helper
parameters are still immutable integers and helper bodies have
no access to main's state, slots, host effects, or local declarations.

The helper call graph must be acyclic. A path may contain at most
eight helpers. For each helper, expanded work is its own parsed
expression-node count plus the expanded work of the callee at
each syntactic call node. This counts repeated calls, including
ones that would inline to no instructions. A helper's expanded
work is limited to 1,024 nodes, and the sum of transitive work
(expanded work minus the direct body size) across call sites
in main is limited to 10,000 nodes per compilation. The previous
16-helper, eight-parameter, 128-node body, parser and executable
instruction bounds still apply. The additional transitive limit
does not reject previously admitted helpers that have no calls.

Each argument evaluates exactly once at its call site, left to
right, even if that parameter is unused. Then the callee inlines
against those immutable scalar registers; returning an existing
register does not add a VM instruction. A trap anywhere within
the call chain traps the invoking transaction and discards all
staged writes. Short-circuited calls still do not execute. There
are no new opcodes or frames, state slots, or fuel rules. Prior
admitted source retains its wire output, and new bytecode still
executes on portable VMs that predate source-level helper chains.

```c
pure int margin(int x) { return triple(x) + 1; }
pure int triple(int x) { return x * 3; }
int main(mut int balance, int delta) {
    balance = balance + margin(delta);
    return balance;
}
```

This changes one bounded source profile, not the native compiler,
state ABI, atomicity contract, distributed protocol, or release status.
