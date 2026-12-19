# ADR 0085: statically inferred receivers for qualified scalar trait calls

In DUR Next, `Trait::auto::method(receiver, ...)` infers the target type
of the existing static scalar interface from the **first** argument.
The trait and method are explicit, so there is no ambient overload or
extension-method search. Existing `Trait::int::method(...)` and
`Trait::Self::method(...)` (in defaults) remain valid and unchanged.

The receiver expression is evaluated once, first. Its type must be
`int` (including `int64`), `bool`, or `float64`, or an opaque function
type parameter with a proof of the chosen trait, including an implication
through its supertraits. No conversion or inference from the result is
allowed. A concrete call must have the unique valid impl on the selected
type. Its arity, arguments, result, defaults and concrete associated types
are subject to the same rules as the existing explicitly typed call.

An abstract receiver is admitted only to a declared `pure static` method
whose parameters and result use plain `Self` or concrete scalar types.
It can use `Self` inputs/results without exposing any associated type
projection as a source-language type. The check links possible dispatch edges
to all applicable concrete implementations in the closed project. This can
conservatively reject a generic recursive component that a future
specializing analysis could prove safe. A declaration contract with no
linked implementation admits a well-typed unused generic body, but cannot
supply any concrete call.

```dur
trait Value { pure static Self inc(Self x); }
trait Measured: Value {}
impl Value for int { static int inc(int x) { return x + 1; } }
impl Measured for int {}
T one_more<T: Measured>(T x) { return Value::auto::inc(x); }
int main() { return one_more(Value::auto::inc(40)); }
```

The native Rust backend emits static typed trait dispatch shims that
delegate once to the same checked implementation function as explicitly
typed calls. These shims implement neither a runtime vtable nor a new ABI.
No struct, borrowed receiver, dynamic method lookup, signature overloading,
blanket impls, or generalized method projection is introduced. Other
profiles continue rejecting traits outside their admitted subset.
