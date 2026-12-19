#!/bin/sh
# Build the real DUR no_std ABI, link a Multiboot guest, and require proof of execution.
set -eu

if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
    echo "usage: $0 DUR_NEXT NEW_OUTPUT_DIR [--wrong-value]" >&2
    exit 2
fi
dur_next=$1
out=$2
case "${3:-}" in
    '') source=kernel.dur
        expected_status=33
        marker='DUR214_QEMU_BOOT_OK sum=42 trap=1 if=0 swint=1' ;;
    --wrong-value) source=wrong_value.dur
        expected_status=35
        marker='DUR214_QEMU_BOOT_FAIL' ;;
    *) echo "unknown boot probe: $3" >&2; exit 2 ;;
esac
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) ;;
    *) echo "boot probe requires a Linux x86_64 build host" >&2; exit 2 ;;
esac

qemu=${QEMU_SYSTEM_X86_64:-qemu-system-x86_64}
for tool in as ld objcopy timeout cmp "$qemu" "$dur_next"; do
    command -v "$tool" >/dev/null 2>&1 || { echo "missing boot probe tool: $tool" >&2; exit 2; }
done
qemu=$(command -v "$qemu")
case "$qemu" in /*) ;; *) qemu=$(pwd)/$qemu ;; esac
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -- "$out" # Do not replace previous artifacts.

"$dur_next" build-freestanding --target x86_64-unknown-none "$here/$source" boot "$out/dur"
as --64 "$here/boot.S" -o "$out/boot.o"
ld -m elf_x86_64 -z max-page-size=0x1000 -z noexecstack --fatal-warnings \
    -T "$here/link.ld" "$out/boot.o" "$out/dur/dur_freestanding_v1_boot.o" -o "$out/kernel.elf"
objcopy -O binary "$out/kernel.elf" "$out/kernel.bin"

if (
    cd -- "$out"
    timeout --kill-after=3s 30s "$qemu" -machine pc -accel tcg -cpu qemu64 -m 32M -smp 1 \
        -nodefaults -display none -monitor none -serial none -parallel none -nic none \
        -no-reboot -kernel kernel.bin \
        -debugcon file:debug.log -global isa-debugcon.iobase=0xe9 \
        -device isa-debug-exit,iobase=0xf4,iosize=0x04 \
        >qemu.stdout.log 2>qemu.stderr.log
); then
    status=0
else
    status=$?
fi
if [ "$status" -ne "$expected_status" ] ||
   ! printf '%s\n' "$marker" | cmp -s - "$out/debug.log"; then
    echo "boot probe failed: QEMU exit $status, expected $expected_status and $marker" >&2
    cat "$out/qemu.stderr.log" >&2
    if [ -f "$out/debug.log" ]; then cat "$out/debug.log" >&2; fi
    exit 1
fi
printf '%s\nqemu_debug_exit=%s\n' "$marker" "$status"
