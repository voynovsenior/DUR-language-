# ADR 0098: qualified associated projections with explicit equality

Ordinary native DUR Next functions can write `<T as Trait>::Member` in
their result, parameter and local type annotations, including as the
element type of an array or inside `Option` / `Result` type annotations
and typed standard constructors. The type parameter and trait are named
explicitly; the selected function must declare that exact associated
member equality on that parameter. The projection normalizes to the
concrete scalar from the equality (including the existing `int64` alias
for `int`).

```dur
trait Decode {
    type Value;
    pure static Self::Value decode(Self input);
}
impl Decode for bool {
    type Value = int;
    static int decode(bool input) { if (input) { return 42; } return 0; }
}
<T as Decode>::Value decode<T: Decode<Value=int>>(T input) {
    <T as Decode>::Value n = Decode::auto::decode(input);
    return n;
}
int main() { return decode(true); }
```

DUR's C-like result type precedes the function's bound list. To normalize
it without inventing compiler types or using Rust inference, the parser
first reads its syntax to reach the declared type parameters, then
reparses any projected result with those recorded equalities. The rest of
the function is read with the same lexical proof set. Projections are
absent from the AST passed to module resolution, type checking and native
emission. Their originating bound declarations remain in the AST and
must still pass all the existing trait, member, import, visibility,
and concrete/abstract call-site checks. Scoped trait spellings follow
the same direct local-name or fully qualified import rules as the
matching bound; there are no aliases or implicit associated-name lookups.

A projection cannot infer a missing type argument: normalizing `<T as
Trait>::Member` to a scalar does not make that occurrence a formal input
of type `T`. No equality is guessed from nearby uses, trait impls
happening to agree, a different same-named member, or a child trait's
own member. Duplicate or missing equality proofs reject. This slice
does not add recursive projections, borrowed projection types, projection from trait
default-local `Self`, or unbounded projection through an abstract
associated type. [ADR 0103](0103-associated-projections-in-nominal-arguments.md)
extends this syntax to concrete scalar nominal arguments.

[ADR 0108](0108-concrete-associated-projections.md) adds concretely linked scalar receiver projections in ordinary functions.
