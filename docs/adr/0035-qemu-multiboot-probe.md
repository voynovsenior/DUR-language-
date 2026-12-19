# ADR 0035: QEMU boot probe for the freestanding DUR object

The [freestanding scalar object](0029-freestanding-scalar-object.md)
can be used from a minimal x86-64 guest. The fixture
[`examples/qemu_boot214`](../../examples/qemu_boot214) is not an OS
distribution or a claim that arbitrary DUR programs can boot.

The build first invokes the real `dur-next build-freestanding` against
`x86_64-unknown-none`. GNU binutils then link the object against a
separate assembly stub. The checked output is both an ELF executable
for inspection and a flat Multiboot v1 image with explicit load, BSS
and entry addresses. The linker fails if the image exceeds its fixed
identity-mapped range. QEMU loads the flat image through its direct
Multiboot path; this requires no GRUB image, host process loader, libc,
or guest runtime library.

The guest transitions from protected mode to x86-64 long mode,
checks the initially zero BSS sentinel and preserves a written
scratch value. It installs one ring-0 IDT gate and triggers software
vector `0x30`. A returning handler increments the private BSS counter
once via `iretq`; IF is asserted clear across the check. It then calls
the linked DUR object through the System V C register ABI, checking
the returned value `42` and the checked divide-by-zero result
`(0, 1)`.

Only after all checks pass does the guest write the exact success
marker and exit through QEMU's ISA debug-exit port. CI also boots the
same stub linked with a deliberately incorrect scalar result. That
run must emit the designated failure marker and different exit code;
an emulator startup failure does not satisfy the negative probe.

This is evidence for one bounded virtual boot and one software
interrupt path. The identity map is not memory isolation, and the
fixture has no external IRQ routing, preemption, timer handling,
devices beyond QEMU diagnostics, or hardware boot support.
