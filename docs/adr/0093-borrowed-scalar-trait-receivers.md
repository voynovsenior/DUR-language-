# ADR 0093: explicit shared and exclusive scalar trait receivers

A scalar static trait method may declare its first parameter as `Self`
(existing value receiver), `ref Self` or `mut ref Self`. A concrete impl
must supply exactly the corresponding `int`/`bool` value or reference
type, including its shared/exclusive kind. Because ordinary DUR scalar
loans currently support only `int` (including `int64`) and `bool`,
a trait containing a borrowed receiver cannot be implemented for
`float64`. Other parameters and the result retain the existing scalar
static signature rules; a method cannot return a borrowed receiver.

```dur
trait Count {
    pure static int get(ref Self cell) { return *cell; }
    static int bump(mut ref Self cell) { *cell = *cell + 1; return *cell; }
}
impl Count for int {}
int main() {
    mut int number = 41;
    int updated = Count::auto::bump(mut ref number);
    return Count::int::get(ref number);
}
```

A call may name the target explicitly or use `Trait::auto::method`. The
inferred form selects the unique implementation on the referent type and
then checks the **full** receiver type, including borrow kind. It never
inserts a borrow, move, dereference, or mutation permission. A caller can
form a borrow from an admitted local/field place, pass a suitable named
loan, or explicitly reborrow in accordance with the existing ownership
rules. Borrowed call arguments stay live until the call, including while
later arguments are evaluated. A default body receives the same concrete
checked loan as an override. The Rust dispatch shim borrows without a copy
or a raw pointer and delegates to the same lowered implementation.

A shared receiver may be `pure static`; an exclusive receiver cannot
promise `pure`, consistent with the existing effects rule for exclusive
parameters. Calls through the inferred and explicit form preserve the
actual implementation's external effects. Borrowed dispatch on an
abstract `T` is not admitted because there is no `ref T` in the present
ownership domain. This change adds no implicit method search, borrowed
returns, new provenance, dynamic dispatch, or C ABI.
