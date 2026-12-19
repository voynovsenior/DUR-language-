# ADR 0153 — Direct checked integer native backend for GNU/Linux x86-64

Status: 2.1.5 development; not a stable conformance claim.

`dur-next emit-asm-x86_64-linux ENTRY.dur` emits GNU assembly without
calling any toolchain. On GNU/Linux x86-64, `dur-next build-direct
ENTRY.dur OUTPUT` uses that assembly with the system assembler/linker
driver `cc`, without invoking Rust or Cargo. The normal native build remains
unchanged and is an independent differential reference.

Both direct entry points use the existing fully type-checked deterministic
scalar source profile and the verified control-flow IR. The direct backend
then admits only signed 64-bit integers, canonical booleans, local slots,
checked/wrapping arithmetic, branches and local calls. Each function has
at most six scalar register parameters, 256 locals and 128 operand slots;
emitted assembly is limited to 16 MiB. On return it preserves the SysV ABI.
Labels are compiler-numbered, not sourced from the input. No ambient DUR
I/O, linked providers, arrays, user-supplied assembly, C export, external
target linking, dynamic types or raw pointers are implemented by this mode.
The tiny native program wrapper prints the result, writes failures to
stderr and ends the process. Its data is local to that process. The
existing 1,000,000 statement/call budget and 128-deep call ceiling apply.

This is one direct machine-code target via a conventional assembler.
It does not establish a comparable direct backend for Windows or macOS,
freestanding support, native provider linkage, or stable compatibility.
