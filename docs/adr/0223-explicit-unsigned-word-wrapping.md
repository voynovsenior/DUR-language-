# ADR 0223: explicit wrapping of ordinary unsigned words

The pure ordinary prelude adds `u64_wrapping_add`,
`u64_wrapping_sub` and `u64_wrapping_mul`, each taking and
returning `uint64`. Their result is reduction modulo 2⁶⁴.
The input types are exact: a signed argument or signed destination
is not coerced. Evaluation remains left to right and an error in
either argument is not recovered by the wrapping operation.

Both native renderers and the existing word C ABI use the same explicit
operation. The verified IR checks the unsigned operand and result
types. The regular operators, signed wrapping functions, legacy ABI,
deterministic admissions, and all VM wire formats are unchanged.
No new host authority is used and no other unsigned width is admitted.

The named Rust test compares verified-IR and checked-AST functions with
an independent 128-bit calculation at limits and seeded inputs, in debug
and speed outputs. Separate C callers compare the word ABI with native C
unsigned arithmetic, including exact statuses. The scalar draft cases
exercise the same boundary, trapping operand order and signed rejection.
