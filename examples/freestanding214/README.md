# DUR freestanding scalar object

Build with Rust 1.100.1 or a compatible Rust toolchain containing the
`x86_64-unknown-none` target. Run these commands from the repository root:

```sh
rustup target add x86_64-unknown-none
cargo build --locked --bin dur-next
target/debug/dur-next build-freestanding --target x86_64-unknown-none \
  examples/freestanding214/math.dur probe probe-out
readelf -h -Ws probe-out/dur_freestanding_v1_probe.o
```

The two artifacts in the new directory are a standalone relocatable ELF
object and its C header. A kernel or bare-metal program must supply its own
linker script, entry point and valid stack and call the declared C symbols.
The object has no undefined symbols and does not provide any boot code.

On **Linux x86-64**, the additional fixture below tests the calling ABI and
arithmetic without libc, the C runtime, or a dynamic loader. It uses Linux
only for the process entry stack and exit syscall; it is **not** a kernel
boot or hardware test.

```sh
cc -std=c11 -O2 -ffreestanding -fno-stack-protector -mno-red-zone \
  -nostdlib -static -no-pie -Iprobe-out \
  examples/freestanding214/linux_start.S examples/freestanding214/linux_probe.c \
  probe-out/dur_freestanding_v1_probe.o -o probe-out/linux-check
probe-out/linux-check
echo "$?"  # 0: all cases passed
```

For the AArch64 no-OS target, install `rustup target add aarch64-unknown-none`,
pass `--target aarch64-unknown-none` and choose a new output directory.
The object has the same header and ABI contract but a different ELF machine
and cannot be linked into the x86-64 caller. See the [AArch64 QEMU boot
test](../qemu_arm64_boot214) for an executing guest, and the [x86-64 QEMU
boot test](../qemu_boot214) for the corresponding x86 virtual machine.
