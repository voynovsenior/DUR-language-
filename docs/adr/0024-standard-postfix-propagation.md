# ADR 0024: typed postfix propagation for standard Option and Result

Status: DUR Next development slice extending ADRs 0019 and 0022. It does not declare stable exception handling, effect analysis, deterministic execution, or a foreign ABI.

```dur
Option<int> increment(Option<int> input) {
    return Option<int>::Some(input? + 1);
}
Result<int, bool> increment_checked(Result<int, bool> input) {
    int value = input?;
    return Result<int, bool>::Ok(value + 1);
}
```

- The postfix `?` shares the member/indexing precedence: it binds more tightly than unary or binary operators. Thus `-x??` applies both `?` operators left-to-right before unary minus. This change does not add arrays or slices of standard wrappers. Each application evaluates its operand once. This slice does not introduce conditional expressions or stand-alone expression statements.
- `Option<T>?` yields `T` on `Some` and returns `None` from the enclosing function on `None`. The enclosing result must be `Option<U>`. `Result<T, E>?` yields `T` on `Ok` and returns the same error payload inside `Err` from the enclosing function; the enclosing result must be `Result<U, E>`. Success types need not match. Error types must match exactly after ordinary lexical type-parameter resolution and call inference; no implicit error conversion, catch, stand-alone try block, or user-defined propagation behavior is added.
- The host wrappers `IntResult` and `BytesResult` are distinct and unsupported. Ordinary results, cross-family operands, unresolved or different error types, and owned/borrowed payloads are not admitted. This feature does not catch runtime traps.
- On propagation, preceding evaluation effects still happen, and any later argument, operand, assignment, or statement is skipped. Existing left-to-right evaluation and boolean short circuit apply normally. Check all source even if unreachable at runtime; `?` does not prove a function returns on the success path.
- The ownership analysis visits the operand and joins its evaluation with an explicit split: the failure edge exits without a successor, and only the success edge participates in subsequent evaluations. No owner or loan can be stored in either standard sum type. Borrowed earlier call arguments remain live through each path that reaches the call; exiting before the call adds no artificial loan use.
- The safe Rust backend uses postfix `?` on fully checked standard wrappers. Because DUR establishes exact error-type identity, Rust's residual operation introduces no error conversion. The optional deterministic-scalar and C ABI admission rules remain unchanged and do not accept this extension.
