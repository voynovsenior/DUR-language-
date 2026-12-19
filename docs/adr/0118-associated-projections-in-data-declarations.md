# ADR 0118: linked concrete projections in data declaration layouts

A struct field or enum payload can name a concrete associated type such
as `<int as Codec>::Value`, including under already supported arrays,
standard wrappers, and nominal scalar argument positions. It resolves
against the unique linked scalar implementation exactly as in ADR 0108
and ADR 0113. Data declarations may precede the corresponding impl.
After normalization, the resulting type must satisfy the existing layout
and payload rules of that declaration; projection does not add a new
aggregate shape or any runtime value.

```dur
trait Codec { type Value; }
impl Codec for int64 { type Value = bool; }
struct Entry<T> { T data; <int as Codec>::Value ready; }
enum Signal { Empty, Value(<int as Codec>::Value) }
int main() {
    Entry<int> x = Entry<int> { data: 42, ready: true };
    match (Signal::Value(x.ready)) {
        Signal::Empty => { return 0; },
        Signal::Value(ok) => { if (ok) { return x.data; } return 0; }
    }
}
```

A bounded generic template may use a fixed, concretely projected scalar
alongside its declared type parameters. The ordinary requirement that
each parameter be used still applies; a projection does not create an
abstract parameter or expand the type-argument domain.

For scoped projects, visibility and direct import are checked at the
data declaration. A public field/payload type cannot expose a private
trait or private nominal base through a projection, including in an
unused template. Fixed projections are checked and canonicalized before
the template is expanded and before layouts are validated. The existing
trait checker still validates the full implementation, methods and
prerequisites. No trait default-local, implementation-binding, borrowed
scalar projection or abstract projection is inferred from a data
declaration. Standalone scalar interfaces and deterministic VM profiles
remain separate.
