# ADR 0110: native Linux ARM64 provider acceptance and GNU driver matching

The repository has two separate provider workflows for Linux AArch64.
The x86-64 lane still cross-builds and runs ARM64 through QEMU user mode.
The native lane uses the repository's `ubuntu-24.04-arm` hosted runner,
checks the runner, kernel, Rust host and GNU compiler's architecture, builds
an AArch64 DUR compiler, and then directly executes an AArch64 DUR
consumer with two independently built provider archives. No QEMU command
or emulator is used by that lane. This is native hosted architecture
evidence when that job succeeds, not a claim about a bare-metal machine
or a substitute for other release gates.

The native acceptance fixture omits `--target` and `--linker`. It asserts
the compiler, provider objects and executable are actually AArch64 ELF,
the artifact/consumer receipts record the AArch64 target, the final ELF
contains precisely the pinned provider's exported functions, and running
the executable returns `42`. The lane fails instead of silently skipping
if its declared native environment is unavailable.

Both the one- and many-provider link commands now explicitly choose the
GNU compiler driver. The default is `cc` for the native target and the
target-prefixed GNU driver for cross-linking. An explicit `--linker`
replaces that driver. The driver's `-dumpmachine` must report the selected
architecture and Linux GNU ABI, before consumer compilation or native
linking. GNU spelling with one optional vendor component is accepted;
musl, x32, other operating systems and wrong architecture are not.
The verified driver is passed to Rust explicitly and is also used for C
consumer compilation/linking. The existing pinned provider receipt,
provider object ELF and final executable ELF checks still apply; successful
driver discovery alone does not establish that the object is compatible.

Use a trusted driver and toolchain. This probe checks the toolchain's reported
target and prevents accidental native/cross fallback. It does not authenticate
the driver, create a hermetic sysroot, or protect against an actively dishonest
compiler. Current scope is GNU Linux x86-64 and AArch64 scalar providers.
