# ADR 0004: DUR Next typed native slice

**Status:** accepted for the experimental `dur-next 0.2.0-alpha.1`, not a DUR 1.0 language specification.

## Scope and compatibility

The established DUR0 CLI and bytecode stay unchanged. A new CLI parses and type-checks a single DUR source file, emits a restricted subset of safe Rust and delegates native compilation to the installed host Rust toolchain. This is native code for the host, not a bytecode upgrade, ABI promise, direct machine-code encoder, or sandbox. A DUR program returns an `int` from `main()`; the wrapper prints one signed integer and uses ordinary OS process status for success/failure.

The executable subset follows the draft for immutable bindings, `mut` binding updates, types, expression precedence, lexical block scope, ordered evaluation, and short-circuit boolean operations. Supported scalar types are `int`/`int64` and `bool`. Decimal integers are parsed as signed-range nonnegative literals with a separate unary minus. Write the minimum integer as `-9223372036854775807 - 1`. No implicit conversions. All arithmetic operations are checked; a trap exits the process nonzero. There is no unsigned wrapping arithmetic.

## Narrow decisions where the draft is incomplete

- **Functions:** mutable globals, effects, recursion across separately linked modules, and advanced modifiers are out of scope. Function signatures are resolved before bodies, so forward calls work. Parameters are immutable. Return analysis is deliberately conservative: a `while` alone does not prove a function returns, regardless of condition. `break` and `continue` are valid only in loops. Types/functions share one top-level namespace; a local binding can shadow a function but is not callable.
- **Records:** named scalar fields and fixed scalar array fields are permitted; nested records and methods are rejected for this slice. A literal names each declared field exactly once, in any order. Its initializers are evaluated in the order written, then stored by field name. Record and array values are copied. Projected fields can be read but not assigned in this version. Aggregate comparison is not supported.
- **Arrays:** `int[N]`/`bool[N]` with a literal length 1–64; only one dimension. Because the draft does not define a literal here, this version uses `[value, ...]`, with homogeneous element types, no implicit conversion, no empty literal, and exact length. A mutable local array can be assigned as a whole or updated as `values[i] = x;` and with supported integer compound assignment. `i` must be `int`. Negative and out-of-range indices trap. An indexed assignment evaluates and bounds-checks the index once, before evaluating the right-hand side.
- **Static limits:** UTF‑8 text up to 65,536 bytes, 10,000 tokens, bounded parser/AST depth. A record is limited to 32 fields and 256 scalar cells; a function is limited to 512 scalar cells across declared parameters and locals. The native wrapper meters function entries, statements and loop checks (1,000,000 ticks), with 128 active DUR calls. These controls are not isolation, a resource guarantee, or on-chain gas semantics.
- **File interface:** the CLI can print the generated Rust, run a temporary compilation, or build a new executable without overwriting an existing file. Build publication uses a hard link on the same filesystem; the target folder needs hard-link support. On Windows, name the output with `.exe`. Rust installation remains necessary for `build` and `run`.

## Explicitly out of scope

Byte arrays with their own integer type, dynamic collections, serialization, modules, standard library capabilities, consensus, storage, network, cryptography and safe foreign interfaces are not present. External cryptography, if added, belongs behind explicit host capabilities using established, reviewed libraries. This milestone is a platform for testing pure state transitions, not for shipping a blockchain or executing untrusted contracts.
