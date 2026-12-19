# ADR 0053: concrete instances of user-defined generic enums

Status: bounded DUR Next native feature. This extends the finite concrete
nominal scheme in [ADR 0047](0047-concrete-generic-records.md) to tagged
unions. It does not make the deterministic bytecode or freestanding
profiles accept tagged unions.

```c
enum Reply<T, U> { Empty, Value(T), WithFlag(T, U) }
Reply<int, bool> answer() { return Reply<int64, bool>::WithFlag(42, true); }
int main() {
    Reply<int, bool> reply = answer();
    match (reply) {
        Reply<int, bool>::Empty => { return 0; },
        Reply<int, bool>::Value(n) => { return n; },
        Reply<int, bool>::WithFlag(n, flag) => {
            if (flag) { return n; }
            return 0;
        }
    }
}
```

A template has one or two unbounded type parameters. Every parameter appears
in at least one payload position, and each position is a declared parameter
or a builtin scalar. Supply `int` (or `int64`), `bool`, or `float64`
explicitly in annotations, constructors, and match patterns. The resolved
template name, including its module, and the argument tuple determine one
nominal type. The existing exhaustive match, tag, payload arity/type and
binding checks act on the specialized enum. For scoped projects, constructors
and patterns use the same direct imports and access checks as annotations.

Generic enums have the ordinary limits of 32 variants and eight payloads
per variant; each linked project permits at most 32 enum templates,
separately from the record template limit. Each template generates three or
nine ordinary enum definitions before layout and lowering. The native
Rust emitter, checked functions, and ownership analysis consume them as
ordinary Copy scalar enums. No generic match inference, recursive payloads,
type bounds, nested type arguments, runtime reflection, C ABI layout, or
serialized tag encoding is introduced.
