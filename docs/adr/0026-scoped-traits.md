# ADR 0026: scoped traits

This extends [scoped functions](0020-scoped-function-modules.md) and
[scoped data types](0021-scoped-data-types.md) to existing marker traits
and scalar static methods. Flat projects and ordinary `module app;`
continue to use the previous linking behavior.

```dur
// lib/rank.dur
module lib.rank;

pub trait Scored {
    static int measure(Self x);
    static int total(Self x) { return Scored::Self::measure(x) + bonus(); }
}
int bonus() { return 2; }
```

```dur
// main.dur
module app scoped;
import lib.rank;

impl lib.rank.Scored for int {
    static int measure(int x) { return x; }
}
T keep<T: lib.rank.Scored>(T x) { return x; }
int main() { return lib.rank.Scored::int::total(keep(40)); }
```

Run `dur-next run examples/scoped_traits/main.dur` to print `42`.

- Traits are private unless marked `pub`. In scoped projects an explicit
  `private trait` selects that same default. Within their declaring module
  use the bare trait name. From another module, use the full dotted name
  of a public trait from a direct import in bounds, implementations and
  static calls. Imports are not re-exports.
- A public function cannot require one of its module's private traits.
  A public trait exposes its declared static method signatures, still
  restricted to the existing scalar and `Self` types.
- Implementations do not declare separate exports; neither `pub impl` nor `private impl` is valid.
  There can be only one implementation for a given resolved trait and
  target in the linked project. An importing module may supply an
  implementation for a directly imported public trait under that rule.
- The default body's names resolve in the trait's declaring module before
  instantiation. A caller or implementation cannot change which helper
  a default refers to. A private helper can still be used inside the
  body of a public default.
- Qualified trait names are lowered to distinct internal identities.
  This does not add trait objects, generic impls, instance methods,
  implicit trait search, or an ABI for scoped projects.
