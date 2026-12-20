# ADR 0021: Scoped data types

[ADR 0026](0026-scoped-traits.md) extends scoped projects to traits.

This extends [ADR 0020](0020-scoped-function-modules.md). Ordinary projects
remain flat unless the entry file declares `module NAME scoped;`. In a
scoped project, user-defined enums and structs now occupy their declaring
module's namespace and are private unless marked `pub`. In scoped projects,
`private struct` and `private enum` explicitly select that same default: the
name remains local and cannot appear in a public interface. Visibility is
optional, not repeatable. `pure` is not a nominal declaration modifier.
Flat linking does not accept visibility on a declaration.

```dur
// lib/codec.dur
module lib.codec;

pub enum Frame { Data(int), Empty }
pub struct Scale { int factor; }
enum Internal { Raw(int) }

pub Frame header() { return Frame::Data(21); }
```

```dur
// main.dur
module app scoped;
import lib.codec;

int main() {
    lib.codec.Frame f = lib.codec.header();
    lib.codec.Scale scale = lib.codec.Scale { factor: 2 };
    match (f) {
        lib.codec.Frame::Data(n) => { return n * scale.factor; },
        lib.codec.Frame::Empty => { return 0; }
    }
}
```

* Outside its declaring module, an enum or struct must be public, directly
  imported, and referred to by its full dotted name. The same applies in
  annotations, variant constructors, record literals, user enum match arms
  and nested `Option` / `Result` types. Inside its module, use the bare type
  name. A public enum exposes all its variants; a public struct exposes all
  its fields. Selective, opaque or field-level exports are not added.
* Public functions cannot expose private types through either parameter
  or return types. Public enums and structs likewise cannot expose them in
  payload and field declarations. This rule traverses every type argument
  of arrays, `Option` and `Result`; naming an imported public type in a
  declaration does not re-export the imported name. Generic type parameters
  are not private nominal declarations.
* The same name can denote distinct nominal types in different modules.
  Names cannot be duplicated within a module, including a type and function
  sharing one name. Source-level lookups resolve before any native lowering,
  without fallback to generated symbols. This is not a binary security
  boundary.
* The existing value/layout rules still apply. In particular, adding
  scoped type names does not add recursive user data types, shared memory,
  individually private record fields, trait/impl namespaces, or scoped
  C ABI exports. The ordinary fixed set of enum payload and record field
  types is unchanged by this ADR.
