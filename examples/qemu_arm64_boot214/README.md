# Boot DUR code on a virtual AArch64 board

On a Linux host with Rust 1.100.1, install GNU cross binutils
(`binutils-aarch64-linux-gnu`), coreutils and QEMU's ARM system emulator
(`qemu-system-arm`). From the repository root:

```sh
rustup toolchain install 1.100.1 --profile minimal --target aarch64-unknown-none
cargo +1.100.1 build --release --locked --bin dur-next
export RUSTUP_TOOLCHAIN=1.100.1
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-good
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-bad-sum --wrong-value
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-bad-trap --wrong-trap
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-bad-svc --wrong-svc
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-no-timer --no-timer
examples/qemu_arm64_boot214/run.sh target/release/dur-next target/arm64-no-eoi --no-eoi
```

All six probe commands succeed only for the specified outcome. The positive
guest's PL011 UART must emit exactly:

```text
DUR214_AARCH64_OK sum=42 divzero=1 overflow=1 recovered=-42 svc=41 el1h=1 timer_irq=27 count=1
```

The two wrong DUR programs must print `DUR214_AARCH64_FAIL reason=sum` and
`DUR214_AARCH64_FAIL reason=trap`, respectively. The third negative probe
runs the correct DUR object but issues the wrong SVC immediate, which must
print `DUR214_AARCH64_FAIL reason=syndrome`. The last two negatives use the same DUR
object but disable timer delivery or omit GIC End of Interrupt; the UART
must show the corresponding failure reasons `timer-timeout` and
`timer-quiesce`. These five guest failures are expected outcomes of these
host tests. Every guest must
power off via PSCI before the timeout and return QEMU status zero. A timeout,
missing devices/emulator, wrong status, missing UART message, extra text
or a wrong marker fails the host script. Set `QEMU_SYSTEM_AARCH64` only if
the emulator is not on PATH. The output directory must be new.

Each output contains `dur/*.o` and its C header, the linked inspection image
`kernel.elf`, the actually booted raw image `kernel.bin`, and the UART/QEMU
logs. This Linux cross build uses an AArch64 system emulator with TCG on a
single virtual Cortex-A53. The positive guest runs a synchronous EL1h SVC
through its vector table, calls the real DUR object from the handler, and
checks the return value, restored flags, stack and link register after ERET.
The positive guest also admits exactly one real virtual-timer interrupt
through its GICv2 IRQ vector, checks that the handler restored the scratch
registers and stack, and calls the DUR object again. See
[ADR 0050](../../docs/adr/0050-qemu-aarch64-virtual-timer.md).
This is not a Linux guest and does not test physical ARM hardware, a
phone boot chain, real-board interrupts, drivers, memory isolation, user
mode or a complete operating system.
