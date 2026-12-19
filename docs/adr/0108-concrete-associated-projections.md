# ADR 0108: concrete associated projections from linked implementations

In an ordinary native DUR Next function, `<int as Trait>::Member`,
`<bool as Trait>::Member`, and `<float64 as Trait>::Member` name the type
bound to that associated member in the exact linked implementation.
The existing alias `int64` designates the same target as `int`.
The form works in return, parameter and local annotations and through
supported array, Option and Result annotations and typed standard
constructors. No generic parameter or local equality proof is needed.

```dur
trait Decode { type Value; pure static Self::Value decode(Self input); }
impl Decode for bool {
    type Value = int;
    static int decode(bool input) { if (input) { return 42; } return 0; }
}
<bool as Decode>::Value read(bool input) {
    <bool as Decode>::Value n = Decode::auto::decode(input);
    return n;
}
int main() { return read(true); }
```

The parser records an internal projection marker that source identifiers
cannot spell. In scoped modules the resolver checks the declaring trait's
identity, direct import and visibility before normalization. Exposed
function annotations cannot name a private trait through a projection.
The normalizer then confirms a declared member, exactly one linked impl
of that trait for the selected scalar, and a valid explicit associated
binding. A type is unavailable from a marker-only trait, an unlinked
implementation, a different same-named trait, or a duplicate implementation.
Ordinary type checking still validates every impl method, prerequisite,
and associated declaration before emitting code. This is a compile-time
type substitution, never a dynamic lookup or a cast.

The lexical generic projection from ADR 0098 is unchanged. This first
concrete slice does not admit concrete projections in bounds, borrowed
scalar projection types, trait signatures or defaults, or separate scalar
provider interfaces. [ADR 0113](0113-concrete-projections-in-nominal-arguments.md)
adds concrete scalar nominal arguments, and
[ADR 0118](0118-associated-projections-in-data-declarations.md) extends
projection to data declarations.
