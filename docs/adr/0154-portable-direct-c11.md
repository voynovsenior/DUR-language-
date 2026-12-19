# ADR 0154 — Portable C11 lowering of verified scalar programs

Status: 2.1.5 development; not a stable conformance claim.

`dur-next emit-direct-c11 ENTRY.dur` prints standalone, deterministic C11
source without invoking the Rust toolchain or an assembler.
`dur-next build-direct-c11 ENTRY.dur OUTPUT` builds via `cc` on
Linux/macOS or `cl.exe` in a Windows MSVC developer environment.
It does not call Rust or Cargo, nor change the ordinary native default.

Lower the verified int/bool SSA-free control-flow graph to numbered C
functions and labels. It admits up to eight scalar parameters, 256
locals and 128 operand slots per function, with a 16 MiB source cap.
No signed integer overflow, implementation-defined signed shifting, or
out-of-range signed cast is used to implement DUR arithmetic: all words
have 64 unsigned bits, bounds are tested, and signed conversion is explicit.
Operands are computed into numbered temporaries before the C call, so
C's unspecified argument evaluation order does not change DUR behavior.
Exceptions are represented by deterministic trap diagnostics and exit.
The same call depth and statement budgets apply.

This alternative backend covers only the verified deterministic source
int/bool subset, not the general host runtime, user-supplied C code,
complex aggregates, freestanding targets or stable release certification.
