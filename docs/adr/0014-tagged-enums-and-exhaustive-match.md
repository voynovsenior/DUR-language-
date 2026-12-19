# ADR 0014: tagged Copy values and exhaustive statement match

Status: bounded DUR Next development slice of the draft grammar and types. It does not declare algebraic-type or ABI stability.

```dur
enum Status { Ready, Failed(int, string) }
int code(Status status) {
    match (status) {
        Status::Ready => { return 0; },
        Status::Failed(value, description) => { return value; },
    }
}
int main() { return code(Status::Failed(42, "example")); }
```

A top-level enum shares the flat project type/name namespace. It has 1–32 uniquely named variants, each with 0–8 positional payload fields. Payload types are `int` (including alias `int64`), `float64`, `bool` and the existing Copy runtime handles `Bytes`, `string`, `Json`, `IntVec`, `IntResult`, `BytesResult`. No recursive or nested aggregate payload, explicit discriminants, owned or borrowed payloads, arrays of enum values, or generic enum parameters. Eligible enums are Copy and can be local bindings, function parameters and return values. Generic substitution for enum types and storing enums in records are outside this slice.

Construct variants as `Enum::Unit` or `Enum::Payload(a, b)`; the selected variant and all positional arities and types are checked. Inputs evaluate once, left to right. In `match (value)` the value evaluates once. Every variant of its enum type must appear exactly once; a pattern uses the same qualified path and provides one fresh immutable local binding per payload slot. Arm bindings have lexical scope and do not escape. Arms have ordinary statement blocks, may return or use enclosing loop control, and do not fall through. Fall-through control after the match is the join of all arm exits. The declaration and the match accept trailing commas. There are no wildcard, guarded, nested or or-patterns, match expressions, error propagation, or stable binary layout promises. Native output uses typed Rust enums as an internal representation.
