# ADR 0015: explicit scalar C ABI v1 profile

Status: development; the interface is versioned, not a declaration of full DUR ABI stability.
The first enabled host/target is Linux x86_64 GNU.

```text
dur-next build-c [--profile debug|speed|size] FILE.dur NAMESPACE NEW_DIR
```

This command uses the existing checked project front end and host `rustc`,
but not Cargo. It produces `dur_abi_v1_NAMESPACE.h` and
`libdur_abi_v1_NAMESPACE.a` in a new directory. Imported source follows the
existing local project rules. `main` is optional and is never exported.
Every other function is exported under `dur_abi_v1_NAMESPACE_FUNCTION`.
Namespaces match `[a-z][a-z0-9]{0,23}`. Exported function names are portable ASCII
identifiers of at most 64 bytes. Pick a namespace that is unique in your
program; linking multiple Rust static runtimes is outside this profile.

Example DUR input `math.dur`:

```c
int quotient(int a, int b) { return a / b; }
bool positive(int a) { return a > 0; }
```

```sh
dur-next build-c --profile speed math.dur demo ./out
cc main.c -Iout out/libdur_abi_v1_demo.a -lgcc_s -lutil -lrt -lpthread -lm -ldl -lc -o demo
```

```c
#include "dur_abi_v1_demo.h"
int main(void) {
    dur_abi_v1_result r = dur_abi_v1_demo_quotient(84, 2);
    return !(r.status == DUR_ABI_V1_OK && r.value == 42);
}
```

## Boundary

- DUR `int` / `int64` is C `int64_t`. A `bool` argument is `uint8_t`;
  only 0 and 1 are valid. Return is the C struct `dur_abi_v1_result` with
  two fields in order: `int64_t value`, `int64_t status`. A boolean result uses
  value 0 or 1. `value` is zero on failures.
- Status codes are 0 success, 1 arithmetic trap (overflow or divide/remainder
  by zero), 2 execution budget exhausted, 3 invalid input, 4 unexpected Rust
  unwind or internal failure.
- Supported code consists of integer and boolean operations, locals,
  branches, loops, and calls between admitted routines. Calls cannot use host
  builtins or reach the skipped `main`. No pointers, buffers, floating point,
  variable-length arguments, alloc/free, host I/O, callbacks or C-to-DUR
  ownership transfer. Non-scalar constructs in exports are rejected even
  if unused. Cross-compilation and linking into another platform are not supported.
- Exports are limited to 32 functions with up to 8 parameters and 256 AST nodes
  each; the call graph must be acyclic with static depth at most 16. Each C call
  gets its own fresh 1,000,000-step budget. No shared global state is used by DUR
  computation in this profile.
- The executable backend's trap path exits the process. The C ABI backend
  instead propagates defined failures as Rust `Result`; a DUR trap never emits
  a panic or exits the caller. The wrapper catches unexpected Rust unwinds
  inside the boundary (`panic=unwind` when built by this CLI); it does not
  control a host process's custom panic hook, termination, or OS failures.
  The generated `no_mangle` attribute is the only lint exception, for explicitly
  validated versioned C symbol names. No unsafe operations or raw pointer
  dereferences are generated.
- Treat native libraries as code, not as a sandbox against hostile C programs.
  The archive contains the Rust standard runtime and links with system
  libraries. Building and linking later with an incompatible toolchain is
  outside the supported profile. The integration test links and runs a real
  C11 harness with GNU `cc` on Linux x86_64.
