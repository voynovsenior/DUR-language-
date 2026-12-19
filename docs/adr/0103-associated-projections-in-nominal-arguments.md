# ADR 0103: proven projections as nominal scalar arguments

The qualified projection from ADR 0098 is accepted in a generic record or
enum argument position inside an ordinary generic function. For example,
`Box<<T as Decode>::Value>` is exactly the same nominal instance as
`Box<int>` when that function proves `T: Decode<Value=int>`. The proof
must still name the same parameter, trait and associated member explicitly.

```dur
trait Decode { type Value; pure static Self::Value decode(Self input); }
impl Decode for bool {
    type Value = int64;
    static int decode(bool input) { if (input) { return 42; } return 0; }
}
struct Box<V> { V value; }
Box<<T as Decode>::Value> boxed<T: Decode<Value=int>>(T input) {
    return Box<<T as Decode>::Value> { value: Decode::auto::decode(input) };
}
int main() { return boxed(true).value; }
```

All existing concrete applications share one normalization path: type
annotations, record literals, enum construction, and typed exhaustive
match patterns. A proven scalar is canonicalized before lowering the
nominal identity, including `int64` to `int`. Independently formed
projected and literal arguments therefore cannot create duplicate
instances. A nominal template still has at most two concrete scalar
arguments. Projected type spellings do not add variable template arguments,
unresolved associated types, inferred equality, or recursive projections.

In expressions, a generic record or enum application still needs an
unambiguous type-argument prefix: a scalar type keyword or the second
`<` of a qualified projection. Ordinary comparison `left < right`
continues using the infix path. Trait and nominal declarations still
obey the existing scope, import and privacy checks.
