# ADR 0101: inlined pure scalar helpers in transaction source

This records the original helper subset. [ADR 0121](0121-dur3-acyclic-helper-chains.md)
extends it with acyclic helper-to-helper calls.

An explicit DUR3 source file may declare up to 16 helpers before its
ordinary `main` entry. Each declaration is
`pure int NAME([int PARAM, ...]) { return EXPRESSION; }` (either spelling
`int` or `int64`), with at most eight immutable parameters and 128
expression nodes. The body is one checked integer expression and can only
read its own parameters. There are no calls in helper bodies (including
self-calls), local declarations, slots, external effects or mutable
parameters. Names within each parameter list and helper names are distinct
non-reserved identifiers. State parameter names may not shadow helpers.

`main` may call a helper in an ordinary integer expression, including in
a branch, loop, assignment, or argument to another call. Every declared
body is checked, even if not used. Calls must name a declared helper and
supply exactly the declared arity. Call arguments evaluate exactly once,
left to right, even when the helper ignores an argument. Parameter reads
reuse its resulting register; the body is evaluated only after all
arguments finish. Calling inside a short-circuited condition neither
evaluates nor charges for that call.

The compiler inlines helper arithmetic with the existing verified
instructions. It never uses an added state slot or passes a state handle.
All emitted instructions retain normal DUR3 fuel cost, including traps
while evaluating an argument or body. No extra invocation tariff or
minimum per-call budget is introduced. Existing bytecode, framing,
state, atomic rollback, and source without helpers retain their behavior.
Ordinary DUR0/1/2 source and the native language do not opt into this
frontend.

```c
pure int twice(int n) { return n + n; }
int main(mut int balance, int delta) {
    balance = balance + twice(delta);
    return balance;
}
```

This is bounded source compilation, not a VM function ABI, recursive
language feature, distributed consensus change, or stable release.
