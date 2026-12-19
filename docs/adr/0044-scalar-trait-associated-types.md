# ADR 0044: scalar associated types in static trait signatures

Status: bounded feature for DUR Next. The established static dispatch and
scoped module rules still apply. This is not a dynamic trait ABI or a generic
projection solver.

A trait may declare up to 16 required member types as `type Member;`.
Each implementation explicitly binds each member once using
`type Member = Concrete;`. The implementation target and each binding must
be `int` (including `int64`), `bool` or `float64`. Bindings are local to
the exact (resolved trait, concrete target) pair, not ambient type aliases.
Declarations, methods, and bindings can appear in any order inside their
respective bodies. A type member and a method use distinct namespaces.

```c
trait Convert {
    type Output;
    static Self::Output convert(Self receiver);
    static Self::Output convert_again(Self receiver) {
        return Convert::Self::convert(receiver);
    }
}
impl Convert for int {
    type Output = bool;
    static bool convert(int receiver) { return receiver != 0; }
}
impl Convert for bool {
    type Output = int;
    static int convert(bool receiver) {
        if (receiver) { return 42; }
        return 0;
    }
}
int main() {
    return Convert::bool::convert_again(Convert::int::convert_again(1));
}
```

The first parameter stays bare `Self`. Later parameters and the return
type can be a concrete scalar, `Self`, or `Self::Member` from the enclosing
trait. Explicit impl methods use concrete types, and the compiler compares
their complete signatures after projection. Defaults specialize to the same
concrete signature and are checked as regular lowered functions. A wrong or
missing type is rejected even when the implementation is never called.
Duplicate impls remain rejected, including when one spells `int64` rather
than `int`. Missing, duplicate, or extra bindings and undeclared members in
signatures are also errors.

In scoped projects, a trait name resolves to its declaring module. A caller
or an implementation in another module imports that module and accesses the
public trait by its qualified name; a private trait cannot be implemented or
called from another module. Two unrelated traits may both declare `Output`
without sharing their bindings. The concrete implementation may live in
another linked module, with the same coherence rules as before.

There is no type member default, chained projection, generic lookup,
projection in ordinary annotations or default bodies, trait object, or
runtime type lookup. Concrete methods still emit regular native Rust
functions, not runtime trait objects. This feature does not expand the
separate deterministic VM, freestanding, or deterministic scalar profile.
