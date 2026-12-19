# ADR 0027: source-bound references to named int and bool places

Status: bounded DUR Next development extension to ADRs 0018 and 0025. It is not a general region discipline or a new Bytes ABI.

```dur
mut ref int relay(mut ref int source) from source {
    return mut ref source;
}
int main() {
    mut int value = 40;
    mut ref int loan = relay(mut ref value);
    *loan = *loan + 2;
    return value;
}
```

The concrete types are `ref int`, `mut ref int`, `ref bool` and `mut ref bool`; `int64` is the same type as `int`. Borrow a named binding using `ref name` or `mut ref name`. A shared borrow accepts an initialized scalar local, scalar parameter, or an active shared/exclusive reference of the same referent type. An exclusive borrow requires a mutable scalar binding or an existing exclusive reference. Parameters passed by scalar value are immutable under the existing rules. The result is a reborrow of the referent, not a reference to the reference binding.

Read such a reference with `*name` (the Copy value is read), or write through `*name = expression;` if its kind is exclusive and the right-hand type agrees exactly. The right-hand side is evaluated before the write; the named reference itself is not rebound. Direct scalar reads and writes participate in the ordinary loan checker: a live exclusive loan suspends independent direct reads, and any live loan suspends independent direct writes. Compatible direct reads and shared loans may coexist. Both direct access and derived loans become available according to last use and the same branch/loop checks as Bytes. Named pattern bindings follow the same rules.

Source-bound results use the existing `from PARAMETER` suffix. The selected parameter must borrow the same referent type; an exclusive result requires an exclusive input. Each return must derive its result from that one designated origin. The compiler does not allow references to escape a local or owned/value parameter. The safe Rust backend preserves the reference kind and named lifetime. Bytes keeps its existing wrapper, conversions, storage behavior, builtins and snapshot semantics; dereferencing a Bytes loan with `*` is not introduced.

No float references, `own int`/new owner forms, projections, compound dereference assignment, reference rebinding, storing or copying references in aggregates, FFI admission, deterministic-profile widening, generic lifetime syntax, or raw pointers are added here.
