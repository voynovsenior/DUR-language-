# ADR 0123: explicit scalar generic calls with associated projections

A generic ordinary function call may supply all type arguments explicitly:
`id::<int>(value)` or `helpers.id::<<int as Codec>::Value>(value)`. Each
argument is a concrete `int` (including `int64`), `bool`, or `float64`,
or a qualified associated projection that proves one of those types.
Both a lexical equality such as `<T as Codec>::Value` and a uniquely linked
concrete projection such as `<int as Codec>::Value` are admitted in
ordinary function bodies.

```dur
trait Codec { type Value; pure static Self::Value decode(Self input); }
impl Codec for bool {
    type Value = int;
    static int decode(bool input) { if (input) { return 42; } return 0; }
}
T keep<T>(T value) { return value; }
int result<T: Codec<Value=int>>(T value) {
    return keep::<<T as Codec>::Value>(Codec::auto::decode(value));
}
int main() { return result::<bool>(true); }
```

The list must match the declared type parameter count, up to eight, in
declaration order. There is no wildcard, partial inference, coercion or
overload selection. The same ordinary input types, trait obligations,
explicit associated equalities, specialization limits and recursion rules
still apply. The generic declaration still needs its usual inferable
input positions; explicitly spelling a type at one call does not legalize
an otherwise invalid declaration. The checker validates the actual value
arguments against the explicit substitution, not the other way around.

The linked resolver checks both the exact callable and each projection's
declaring trait, including direct import and privacy. The exact linked
scalar projection is normalized before checking the call. The native
emitter passes the checked scalar tags to the same Rust function, and
loan checking uses the same canonical source-of-return contract as an
inferred call. There is no new runtime dispatch. Bare `f<T>(...)`,
explicit instantiation of builtins/static methods/nongeneric functions,
trait default-local explicit calls, and general non-scalar type arguments
are outside this slice.
