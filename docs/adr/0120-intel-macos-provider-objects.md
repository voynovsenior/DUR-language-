# ADR 0120: Intel macOS uses the same pinned scalar provider contract

Add `macos-x64` for Intel macOS alongside `macos-arm64`. Both use real
Mach-O objects and the same pure scalar interface and C wire layout, but
provider receipts, relocatable objects and final executables are target-bound.
Intel requires the generic x86-64 CPU type/subtype; Apple Silicon requires
the Arm64 CPU type and subtype. Each target rejects an object from the
other even if the contract and every exported symbol name are identical.

In addition to macOS `LC_BUILD_VERSION`, Intel accepts the legacy
`LC_VERSION_MIN_MACOSX` emitted by the default `x86_64-apple-darwin` Rust
target. The Intel legacy command is not accepted for Arm64. Other platform,
indirect binding, undefined, weak, unexpected or non-instruction symbols
continue to fail the Mach-O rules from ADR 0115.

On native Intel macOS, the link driver defaults to `macos-x64`, checks that
the trusted C driver reports an x86-64 Apple Darwin target, uses target
Rust and the native SDK, then checks the target Mach-O executable and final
provider exports with Apple `nm`. The bridge's scalar C ABI is still
isolated from the safe Rust consumer. Linking macOS artifacts requires a
host with the matching native architecture; cross-object building and
pinned inspection need no matching SDK link. The existing Apple Silicon
workflow and inspector's exact pin checks remain unchanged.

A distinct `macos-15-intel` CI workflow requires a genuine X64 hosted
runner, native Intel Rust and SDK, then directly runs one DUR program
linked to two separately built Intel providers. A Linux cross-object
acceptance test uses the real Rust target, checks both directions of
wrong-Mach-O-CPU rejection and verifies the exact archive/contract without
any native linking tools. This is format and contract evidence only; a
native Intel CI result is necessary to claim native linkage/execution.
