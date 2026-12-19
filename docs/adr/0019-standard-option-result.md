# ADR 0019: concrete instantiations of standard Option and Result

Status: bounded DUR Next development slice. This is not a frozen generic type system or stable layout.

```dur
Option<Result<int, bool>> fetch() {
    return Option<Result<int, bool>>::Some(Result<int, bool>::Ok(42));
}
int main() {
    match (fetch()) {
        Option::None => { return 0; },
        Option::Some(result) => {
            match (result) {
                Result::Ok(value) => { return value; },
                Result::Err(code) => { return -1; },
            }
        },
    }
}
```

`Option<T>` has a zero-payload `None` and a single-payload `Some(T)`. `Result<T, E>` has single-payload variants `Ok(T)` and `Err(E)`. Constructor sites include the complete type arguments, even when one payload type is not evident from the expression. No qualifier or parameter inference is implied. The top-level standard names `Option` and `Result` are reserved in this profile; rename earlier local or global declarations using those exact spellings. Pattern paths omit type arguments: the exact instantiation comes from the scrutinee. Each variant is mandatory, exactly once. Payload bindings remain immutable and scoped to their arm; no default/wildcard branch is introduced. Scrutinees and constructor payloads evaluate once.

Standard forms can occur in locals, ordinary function signatures and concrete results. A payload type is a scalar, an existing Copy runtime handle, a flat user-defined Copy enum, or another valid concrete standard form. Up to 16 nested standard type constructors are permitted. Arrays/structs, references and owners, generic placeholders and arbitrary generic user types are not admitted as payloads. Types from different instantiations never convert implicitly. For inherited static trait defaults, `Self` is substituted with the concrete implementing scalar before validation, including inside these wrappers and constructor type arguments. Existing dedicated host IntResult and BytesResult APIs are unchanged; these wrappers are not implicit replacements for them.

Option/Result lower to Rust's value enums as an internal representation. No ABI/serialization representation is promised. No `?`, iterator protocol, abstract generic substitution, or effect on deterministic-profile acceptance is introduced here.
