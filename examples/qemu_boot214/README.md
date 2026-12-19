# DUR freestanding guest: QEMU boot probe

On a Linux x86-64 build host, install GNU binutils, coreutils, QEMU's x86
system emulator and Rust 1.100.1 with the `x86_64-unknown-none` target. From
the repository root:

```sh
rustup toolchain install 1.100.1 --profile minimal --target x86_64-unknown-none
cargo +1.100.1 build --locked --bin dur-next --release
RUSTUP_TOOLCHAIN=1.100.1 examples/qemu_boot214/run.sh \
  target/release/dur-next target/qemu-boot-ok
RUSTUP_TOOLCHAIN=1.100.1 examples/qemu_boot214/run.sh \
  target/release/dur-next target/qemu-boot-wrong --wrong-value
```

The positive fixture prints
`DUR214_QEMU_BOOT_OK sum=42 trap=1 if=0 swint=1` and insists on QEMU status
33. The negative fixture boots the same stub with a separately compiled
DUR function returning the wrong answer. It must reach the guest's
`DUR214_QEMU_BOOT_FAIL` path and QEMU status 35. A missing QEMU,
timeout, early exit, wrong status, missing marker, or mismatched marker
fails the shell probe. The destination directory must not already
exist. Set `QEMU_SYSTEM_X86_64` to an explicit wrapper for local QEMU
installs if needed.

Each directory contains the linked `kernel.elf` (for inspection), the
flat Multiboot v1 `kernel.bin` (the file QEMU boots), the emitted no-OS
DUR object and its C header, and QEMU/debug-console logs. The guest is
limited to the fixture's single x86-64 virtual CPU, a small identity
map, a private stack and one ring-0 software interrupt. Its IF flag
stays clear. No network, external interrupts, timer, drivers, memory
isolation, user mode or boot on physical hardware is tested.
