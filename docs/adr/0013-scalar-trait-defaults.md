# ADR 0013: default bodies for scalar static trait methods

Status: 2.1.4 development extension to ADR 0010 only. This does not discharge stable trait or language requirements.

An explicit scalar implementation can omit a method whose declaration provides a body instead of a semicolon. It must still provide all other methods, and every explicit method must exactly match the declared signature after substituting its scalar for `Self`. Methods added outside a declaration, duplicate methods/implementations, and implementations outside the scalar profile remain invalid. A declaration by itself grants no implementation. Empty marker traits are unchanged.

```dur
trait Rank {
    static int base(Self value);
    static int rank(Self value) { return Rank::Self::base(value) + 1; }
}
impl Rank for int {
    static int base(int value) { return value; }
}
int main() { return Rank::int::rank(41); }
```

Defaults are syntax-checked templates. Each *inherited* body is checked once at its concrete implementation type, even if never called. A template with no inheriting implementation is not type-checked; diagnostics identify the concrete method upon failed instantiation. The design makes no claim that a default is valid for arbitrary `Self`. A concrete scalar replaces `Self` in the signature, local type annotations, and the target of an explicit qualified `Trait::Self::method(...)` in a default body. This last form resolves through the ordinary selected implementation, including explicit overrides. It is not accepted outside default bodies. Ordinary checking, ownership analysis, stack and evaluation rules apply to every generated method, including mutually calling methods. Where `Self` would denote a type in this context, it cannot name a record literal.

Resolve after merging the local project. There is at most one expansion per trait/method/concrete target: three scalar copies per declaration across the local project, and the existing parser limits apply to all source and body shapes. No method bodies are executed during resolution, and no new ABI, dynamic execution, associated types or receiver syntax are introduced.
