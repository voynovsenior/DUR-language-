# ADR 0015: explicit scalar C ABI v1 profile

Status: development; the interface is versioned, not a declaration of full DUR ABI stability.
The implemented host/target pairs are Linux x86_64 GNU, macOS Apple Silicon
ARM64 (`aarch64-apple-darwin`), macOS Intel x86_64
(`x86_64-apple-darwin`), and Windows x64 MSVC (`x86_64-pc-windows-msvc`). A CLI builds a library for its own architecture,
including an Intel CLI under Rosetta; use the ARM64 CLI on Apple Silicon
to produce an ARM64 archive. This is native compilation, not a universal
binary or a cross-compiler.

```text
dur-next build-c [--profile debug|speed|size] FILE.dur NAMESPACE NEW_DIR
```

This command uses the existing checked project front end and host `rustc`,
but not Cargo. It creates a new directory containing:
- `dur_abi_v1_NAMESPACE.h`;
- `libdur_abi_v1_NAMESPACE.a` on Linux/macOS, or `dur_abi_v1_NAMESPACE.lib`
  (COFF) on Windows x64 MSVC;
- `dur_abi_v1_NAMESPACE.link.rsp`, with the ordered native archive
  dependencies reported by rustc;
- `dur_abi_v1_NAMESPACE.abi.json`, the checked scalar layout and export
  descriptor specified in [ADR 0055](0055-c-abi-layout-manifest.md).

Pass the response file to the linking program **after** the archive. It is
a linker response file, not a shell script. On Windows the response file
allows bare SDK library names and `/defaultlib:msvcrt` only: no external
paths or other linker directives. Use the x64 MSVC Build Tools and Windows
SDK in an x64 Developer Command Prompt and compile the C caller with the
dynamic CRT (`/MD`, including with DUR's `debug` profile), not `/MT` or
`/MDd`. Windows ARM64, Win32 x86, GNU/MinGW and DLL export are not supported.
Imported source follows the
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
# Linux GNU:
cc main.c -Iout out/libdur_abi_v1_demo.a @out/dur_abi_v1_demo.link.rsp -o demo

# Apple Silicon, with Xcode Command Line Tools installed:
xcrun --sdk macosx clang -arch arm64 main.c -Iout \
  out/libdur_abi_v1_demo.a @out/dur_abi_v1_demo.link.rsp -o demo
# Use -arch x86_64 on an Intel Mac with the Intel DUR CLI.
```

```bat
rem Windows x64 MSVC Native Tools Command Prompt:
dur-next.exe build-c --profile speed math.dur demo out
cl.exe /nologo /TC /std:c11 /MD /Iout /c main.c /Fomain.obj
link.exe /nologo /machine:x64 /out:demo.exe main.obj out\dur_abi_v1_demo.lib @out\dur_abi_v1_demo.link.rsp
demo.exe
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
  C11 harness with `cc` on Linux x86_64 and SDK Clang on native macOS runners.
  On macOS it also checks the archive architecture with `lipo` before linking.
  The Windows integration is a separate native MSVC job, using `cl.exe`
  and `link.exe /MACHINE:X64`. It exercises all build profiles, the
  16-byte struct result (returned indirectly on MSVC x64), eight ordered
  inputs, arithmetic traps, invalid Booleans and fuel exhaustion. To run
  locally from an x64 Native Tools terminal, use
  `cargo test --locked --release --test c_abi -- --include-ignored`.

The two-file flat-import test builds one archive with a local imported function
and an entry-file wrapper, then moves the artifact directory and removes the DUR
sources before compiling and running a C caller. It checks both exports, trap
status and recovery, and that rebuilding with a missing import publishes no
new archive. This is not separate module compilation or linking multiple Rust
runtimes; each claimed target still needs its own native run.

The targets and response-file mechanism follow the
[Rust macOS target documentation](https://doc.rust-lang.org/rustc/platform-support/apple-darwin.html)
[Microsoft x64 calling convention](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention),
and [rustc native static library print option](https://doc.rust-lang.org/rustc/command-line-arguments/print-options.html#native-static-libs).
