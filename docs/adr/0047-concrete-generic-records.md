# ADR 0047: concrete instances of user-defined generic records

Status: bounded DUR Next native feature. Named records can now be templates
with one or two unbounded type parameters. A template field is a builtin
scalar or one of those bare type parameters. Every type parameter must occur
in at least one field.

[ADR 0128](0128-fixed-owned-fields-in-record-templates.md) additionally
permits a direct fixed `own Bytes` field. This produces an affine ordinary
record after specialization; the set of type arguments does not expand.

```c
struct Pair<T, U> { T left; U right; }
Pair<int64, bool> choose(int value) {
    return Pair<int, bool> { left: value, right: true };
}
int main() {
    Pair<int, bool> result = choose(42);
    if (result.right) { return result.left; }
    return 0;
}
```

The concrete argument domain is `int` (also `int64`), `bool`, and
`float64`. A concrete type and a generic record literal both explicitly
list their arguments. Different argument tuples are separate nominal
types, even when their fields fit the same representation. Ordinary
record-variable initialization, field reads, concrete function arguments
and returns, and the same record field borrow rules apply after
instantiation. No conversion between different instantiations is inferred.

Scopes work as for non-generic records. For example, a caller uses
`inventory.Pair<int, bool>` and the matching literal after directly
importing the module that exports `Pair`. Visibility is checked on the
template name, and nominal identity includes the resolved module. Public
declarations may not expose instances of a private template. Scoped modules
with templates of the same name do not share instances.

The compiler validates templates before checking the concrete program. A
linked project may contain at most 32 templates and an individual template
at most 32 fields. The argument domain is finite, so the compiler eagerly
creates three or nine ordinary nominal records per template (at most 288
per linked project). Type identity is internal, cannot be forged by a source
identifier, and lowers through existing layout, ownership, and Rust
emission. This does not change ordinary field or stack/cell limits.

This revision does not add parameterized enums, nested types as template
arguments, recursive/template fields, generic bounds, inferred arguments,
generic methods, or polymorphic layouts. Unsupported combinations still
follow the checks for ordinary records. The deterministic scalar, portable
VM, and C ABI/freestanding profiles are not broadened.
