# ADR 0040: AArch64 freestanding scalar object and QEMU virt guest

Extend ADR 0029's explicit no-OS scalar profile to
`aarch64-unknown-none`. The source restrictions, symbol names, numeric
statuses and C header do not change. The two targets are selected explicitly;
neither a host triple nor an unrecognized architecture may fall back to the
host. Use the same target's Rust core package as the compiler that runs rustc.

Both objects must be little-endian ELF64 ET_REL with System V OSABI/version
zero and no processor-specific flags. The requested x86-64 target requires
EM_X86_64 (62); the requested AArch64 target requires EM_AARCH64 (183).
The existing exported-symbol, import, TLS and dynamic-section checks apply
to both. ELF metadata alone is not proof of calling convention or execution.

On AArch64 the LP64 C ABI returns this particular two-i64 struct in
x0 (value) and x1 (status). The [QEMU virt fixture](../../examples/qemu_arm64_boot214)
links the actual CLI-emitted object with a small assembly caller and boots it
on a virtual Cortex-A53. The caller tests successful addition, division by
zero, signed addition overflow and a successful division after both traps.
It prints a precise result on the guest UART and powers the machine off via
PSCI. Two independently compiled wrong programs must reach **different**
failure markers. The fixture does not use a host OS, libc, semihosting,
or a network device inside the guest.

This is evidence for one bounded scalar ABI and one single-vCPU virtual
machine. It does not imply a general kernel, interrupt or MMU support,
full AAPCS64 coverage, Android support or a successful phone boot.
