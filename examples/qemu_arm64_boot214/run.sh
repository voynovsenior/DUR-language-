#!/bin/sh
# Boot a bounded, repository-owned AArch64 guest. There is no host semihosting.
set -eu
if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
    echo "usage: $0 DUR_NEXT NEW_OUTPUT_DIR [--wrong-value|--wrong-trap|--wrong-svc|--no-timer|--no-eoi]" >&2
    exit 2
fi
dur_next=$1
out=$2
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
source="$here/../qemu_boot214/kernel.dur"
define=''
case "${3:-}" in
    '') marker='DUR214_AARCH64_OK sum=42 divzero=1 overflow=1 recovered=-42 svc=41 el1h=1 timer_irq=27 count=1' ;;
    --wrong-value) source="$here/../qemu_boot214/wrong_value.dur"
        marker='DUR214_AARCH64_FAIL reason=sum' ;;
    --wrong-trap) source="$here/wrong_trap.dur"
        marker='DUR214_AARCH64_FAIL reason=trap' ;;
    --wrong-svc) define=DUR214_BAD_SVC
        marker='DUR214_AARCH64_FAIL reason=syndrome' ;;
    --no-timer) define=DUR214_NO_TIMER
        marker='DUR214_AARCH64_FAIL reason=timer-timeout' ;;
    --no-eoi) define=DUR214_NO_EOI
        marker='DUR214_AARCH64_FAIL reason=timer-quiesce' ;;
    *) echo "unknown ARM probe: $3" >&2; exit 2 ;;
esac
qemu=${QEMU_SYSTEM_AARCH64:-qemu-system-aarch64}
for tool in aarch64-linux-gnu-as aarch64-linux-gnu-ld aarch64-linux-gnu-objcopy timeout cmp "$qemu" "$dur_next"; do
    command -v "$tool" >/dev/null 2>&1 || { echo "missing ARM probe tool: $tool" >&2; exit 2; }
done
qemu=$(command -v "$qemu")
case "$qemu" in /*) ;; *) qemu=$(pwd)/$qemu ;; esac

mkdir -- "$out"
"$dur_next" build-freestanding --target aarch64-unknown-none "$source" boot "$out/dur"
if [ -n "$define" ]; then
    set -- --defsym "$define=1"
else
    set --
fi
aarch64-linux-gnu-as "$@" "$here/boot.S" -o "$out/boot.o"
aarch64-linux-gnu-ld --no-undefined --fatal-warnings -z max-page-size=0x1000 -z noexecstack \
    -T "$here/link.ld" "$out/boot.o" "$out/dur/dur_freestanding_v1_boot.o" -o "$out/kernel.elf"
aarch64-linux-gnu-objcopy -O binary "$out/kernel.elf" "$out/kernel.bin"
status=0
(
    cd -- "$out"
    timeout --kill-after=3s 30s "$qemu" -machine virt,gic-version=2,secure=off,virtualization=off \
        -cpu cortex-a53 -accel tcg -m 128M -smp 1 -nodefaults -display none -monitor none \
        -serial file:uart.log -nic none -no-reboot -kernel kernel.bin >qemu.stdout.log 2>qemu.stderr.log
) || status=$?
if [ "$status" -ne 0 ] || ! printf '%s\n' "$marker" | cmp -s - "$out/uart.log"; then
    echo "AArch64 boot probe failed: QEMU exit $status, expected poweroff (0) and $marker" >&2
    cat "$out/qemu.stderr.log" >&2
    if [ -f "$out/uart.log" ]; then cat "$out/uart.log" >&2; fi
    exit 1
fi
printf '%s\npsci_poweroff_exit=%s\n' "$marker" "$status"
