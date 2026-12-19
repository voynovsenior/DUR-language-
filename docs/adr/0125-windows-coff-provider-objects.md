# ADR 0125: pinned Windows x64 MSVC provider objects

The checked scalar provider format adds target `windows-x64-msvc`.
Its payload is a real x86-64 MSVC COFF relocatable emitted by the pinned Rust
target `x86_64-pc-windows-msvc`, not a PE executable or ELF substitute.
Provider receipts and the caller's independent archive pin bind that target,
exact canonical interface and object bytes. Explicit-target `inspect` can
verify these archives without an MSVC installation or native linking tools.
The Linux cross acceptance uses actual Rust-produced COFF objects; it is
not evidence that a Windows executable ran.

The bounded verifier requires normal AMD64 COFF with no executable/optional
header, a bounded section/string/symbol inventory, nonoverlapping file
regions and regular code/read-only/unwind sections. It rejects writable
payloads, link directives, TLS or loader sections, undefined and weak
symbols, unexpected exports and relocation overflow tables. Exports are
exact strong external function symbols in code. Relocations must refer to
defined primary section symbols and use the admitted AMD64 kinds with valid
widths and nonoverlapping, in-range sites. The verifier is deliberately a
subset checker for the trusted pinned compiler, not a general COFF loader
or a substitute for trusting the producer.

Native x64 Windows with Rust MSVC and the Visual Studio x64 developer tools
can use the same `build`, `inspect` and single-provider `link-dur`
commands (use an `.exe` output). It stages the exact checked COFF object,
compiles the existing pointer-free scalar ABI bridge and a real scoped DUR
main, uses the verified MSVC x64 environment and `link.exe`, and checks the
final PE32+ AMD64 executable before no-overwrite publication. Rust generates
both sides of the MSVC C aggregate-return convention from the same
layout-checked result; this is not assumed to be the GNU convention.
`link` for C consumers and `link-dur-many` remain unsupported on this target
until the final linked export proof is implemented for PE.

A separate Windows x64 hosted acceptance workflow builds the native compiler,
links one checked provider object into a real DUR executable and invokes the
result, also checking its status/trap behavior. That workflow must pass on the
target commit before native Windows behavior is counted as verified.
