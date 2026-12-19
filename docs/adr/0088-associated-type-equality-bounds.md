# ADR 0088: concrete associated-type equalities in generic bounds

A function type parameter may refine a trait bound with explicit associated
type equalities: `T: Convert<Input=int, Output=bool>`. Each equality
declares one member of that exact trait, and binds it to `int` (including
`int64`), `bool`, or `float64`. A bound may list at most eight distinct
members. The established conjunction `+` combines multiple trait bounds.
A supertrait's member must be constrained on a bound that names that
supertrait; an unrelated trait with a member of the same name is no proof.

```dur
trait Convert {
    type Input;
    type Output;
    pure static Self::Output convert(Self receiver, Self::Input value);
}
impl Convert for int {
    type Input = int64;
    type Output = bool;
    static bool convert(int receiver, int value) { return receiver == value; }
}
bool read<T: Convert<Input=int, Output=bool>>(T receiver) {
    return Convert::auto::convert(receiver, 42);
}
int main() { if (read(42)) { return 42; } return 0; }
```

Every generic call first infers its usual type arguments and proves ordinary
trait obligations. A concrete argument's existing impl must bind the member
to the exact listed scalar type. An abstract argument must carry the same
bound equality in its own function contract, even if all presently linked
impls happen to agree. No equality is inferred from the return or use site,
and equality checks do not infer missing generic arguments.

The transitive effect and conservative recursive-component checks for
`Trait::auto::method` still apply. The generic receiver requires a
`pure static` declaration. For any associated member in the method's
signature, the checker now looks up its exact equality before determining
the result and trailing argument types. The Rust backend uses the same
associated equality on its emitted trait generic bound; it neither coerces
a type nor introduces runtime lookup.

This slice does not add arbitrary projection syntax in annotations,
abstract-to-abstract associated equalities, trait objects, generic impls,
or blanket inference of a scalar associated type.
