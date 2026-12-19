# ADR 0029: Freestanding scalar object

`dur-next build-freestanding --target x86_64-unknown-none FILE.dur NAMESPACE NEW_DIR`
emits a relocatable ELF object and a C header, named
`dur_freestanding_v1_NAMESPACE.o` and `dur_freestanding_v1_NAMESPACE.h`.
The caller supplies the linker, memory layout, executable entry and stack.
There is no dependency on libc, an allocator, the host runtime, a dynamic
loader, an OS ABI or ambient capabilities in the object itself.

The source subset is shared with the existing bounded scalar C ABI:
1–32 concrete `int`/`bool` exported functions, at most eight parameters
per function, at most 256 AST nodes per function and acyclic calls capped at
depth 16. Checked arithmetic and a per-invocation budget of 1,000,000 ticks
bound loops and calls. The optional checked `main` is never exported.
External runtime calls, aggregate values, references and generic code are
outside this profile. Scoped linking does not imply C exports.

Each symbol uses the target's C calling convention and returns two
`int64_t` fields: value, then status. The header defines status 0 for
success, 1 for an arithmetic trap, 2 for budget exhaustion, 3 for an invalid
Boolean wire value, and 4 for an internal fallthrough guard. Failure returns
zero in the value field. Boolean inputs are `uint8_t` 0 or 1. There is no
unwind handler. These statuses are for checked DUR operations, **not** a
promise to recover from compiler bugs, hardware faults or arbitrary callers.

The backend emits `#![no_std]` Rust, uses Rust's portable target package
for `x86_64-unknown-none` with panic abort and no red zone, and validates the
result before publishing it: tiny bounded ELF reader, expected
architecture/type, no named import or TLS/dynamic sections, and exactly
the generated exported symbols. The existing hosted `build-c` remains
unchanged.

The sample under [examples/freestanding214](../../examples/freestanding214)
includes a Linux x86-64 **no-libc** link/execution harness. This proves a
specific object was consumable on that calling ABI and returns its expected
values/traps. It does not prove a bare-metal boot, kernel port, real-board
operation, a bounded stack-size certificate or OS conformance.

[ADR 0040](0040-aarch64-freestanding-scalar.md) extends this profile to
AArch64 and documents the actual QEMU guest used to test that ABI.
