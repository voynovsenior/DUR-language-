# ADR 0061: hosted integer records passed to C exports by value

`dur-next build-c-records [--profile debug|speed|size] FILE NAMESPACE NEW_DIR`
opts into a distinct hosted ABI, `dur_record_abi_v1`. Existing scalar
`build-c`, its descriptor, and the freestanding ABI remain unchanged.

A program can declare 1–16 distinct named flat records, each with 1–4
`int` (or `int64`) fields. Names must be portable ASCII identifiers of at
most 64 bytes. All fields are signed 64-bit, in source declaration order;
record size is 8 times the field count, alignment 8, offsets 0, 8, ...
The generated C header defines `struct dur_record_abi_v1_NAMESPACE_record_NAME`;
each C member is named `dur_FIELD`. Prefixing every member permits C keywords
as DUR member names. Integers and Booleans can still be passed as in the
scalar ABI. Record parameters use the C struct **by value**, not an array or
pointer. The platform C ABI chooses its register/stack and hidden-result
conventions. The DUR implementation can read fields or forward the parameter
to another admitted function. Return values remain scalar, through the
two-word value/status result, with the original trap codes and fuel contract.

Rust emits `repr(C)` records with compile-time size/alignment/offset checks.
The generated C11/C++11 header also rejects incompatible caller packing at compile time.
The record descriptor has format `dur-c-record-abi-layout-v1` and includes
`records` in declaration order: DUR name, C tag, size, alignment, ordered
field names, C member names and offsets. All members have type `int64_t`.
Exports name the complete C parameter types in order. Scalar-only tooling
must reject this distinct format.

References, nested or generic records, non-integer fields, record literals,
record locals and record returns are not admitted. No pointer conversion,
serialized representation, or ABI for heap-managed DUR values is implied.
This is development functionality, not a declaration of stable ABI coverage.
