# ADR 0022: parametric signatures for standard Option and Result

Status: bounded DUR Next development extension, not a stable ABI or general user-defined generic type system. Supersedes the corresponding direct-occurrence rule in ADR 0007 and concrete-only rule in ADR 0019.

```dur
Option<T> wrap<T>(T value) { return Option<T>::Some(value); }
T unwrap_or<T>(Option<T> value, T fallback) {
    match (value) {
        Option::Some(found) => { return found; },
        Option::None => { return fallback; },
    }
}
int main() { return unwrap_or(wrap(42), 0); }
```

A generic function's declared type parameters may appear inside a standard `Option` or `Result` in its parameters, return type, local annotations and explicit constructor type arguments. Input-driven inference descends only matching Option/Result shapes; e.g., `Result<Option<T>, E>` matches that same outer shape, then recursively infers `T` and `E`. Repeated parameter occurrences must agree exactly. Every declared type parameter must occur directly or in one of these positions in at least one formal input. Contextual return-only inference, explicit call type arguments, default parameters, variance, and type conversion remain out of scope.

Inferred leaves are the existing scalar/Copy runtime type arguments or caller-scoped type parameters. A parameter cannot stand for an aggregate, a user enum even if Copy, another whole Option/Result, or a reference/owner. Concrete expressions/specific signatures may still use all previously permitted concrete payloads. Treat caller placeholders as opaque leaves and never reinterpret a caller name in the callee scope. Thus existing monomorphization limits still bound expansion; existing restrictions on generic recursion, marker bounds and payload depth remain. Match uses the same exhaustive rules and scoped payload bindings. Constructors still include explicit type arguments, which may now refer to the current function's parameters.

The native backend uses Rust's checked generic Option/Result internally and performs specialization there. No new effect, lifetime, error propagation, or representation/ABI promise follows.
