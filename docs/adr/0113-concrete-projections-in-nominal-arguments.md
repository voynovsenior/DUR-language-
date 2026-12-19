# ADR 0113: linked concrete projections as nominal scalar arguments

The concrete projection from ADR 0108 may now supply an argument to a
generic record or enum. `Box<<int as Trait>::Member>` names the same
nominal instance as `Box<bool>` when the unique linked `impl Trait for int`
binds `Member` to `bool`. Concrete and lexically proved generic
projections can appear together in the same one- or two-argument shape.

```dur
trait Decode { type Value; }
impl Decode for int64 { type Value = bool; }
struct Flag<T> { T value; }
Flag<<int as Decode>::Value> flag() {
    return Flag<<int64 as Decode>::Value> { value: true };
}
int main() { if (flag().value) { return 42; } return 0; }
```

Signatures, local annotations, record literals, enum constructors and
exhaustive match patterns use one canonical nominal identity. The parser
carries an unresolved nominal application in a distinct internal
encoding that cannot be spelled by a source identifier. That encoding is
not accepted by the canonical nominal instance decoder. Scoped resolution
checks both the record/enum name and the exact projected trait in the
context of the occurrence, including direct imports and public signature
visibility. Linked normalization then proves the same unique concrete
implementation and associated binding as ADR 0108. It converts the
argument to the ordinary scalar tag before any instance is materialized.
Malformed, missing, duplicate, hidden or unrelated proofs cannot select a
nominal instance.

This is not generic template inference or support for arbitrary symbolic
type arguments. The argument limit and supported scalar tags remain
unchanged. [ADR 0118](0118-associated-projections-in-data-declarations.md)
also admits these arguments where an existing data declaration layout
accepts a nominal type.
