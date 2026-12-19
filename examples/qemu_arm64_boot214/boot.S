/* QEMU virt only, no firmware calls to the host filesystem or console. */
.section .text.boot,"ax",%progbits
.balign 16
.globl _start
.type _start, %function
_start:
    ldr x9, =stack_top
    mov sp, x9
    /* AAPCS64: two signed 64-bit arguments; {value,status} in x0,x1. */
    mov x0, #39
    mov x1, #3
    bl dur_freestanding_v1_boot_sum
    cmp x0, #42
    b.ne bad_sum
    cbnz x1, bad_sum

    mov x0, #42
    mov x1, #0
    bl dur_freestanding_v1_boot_divide
    cbnz x0, bad_trap
    cmp x1, #1
    b.ne bad_trap

    mov x0, #0x7fffffffffffffff
    mov x1, #1
    bl dur_freestanding_v1_boot_sum
    cbnz x0, bad_trap
    cmp x1, #1
    b.ne bad_trap

    mov x0, #-85
    mov x1, #2
    bl dur_freestanding_v1_boot_divide
    cmn x0, #42
    b.ne bad_recovery
    cbnz x1, bad_recovery

    adr x2, ok
    b print
bad_sum:
    adr x2, wrong_sum
    b print
bad_trap:
    adr x2, wrong_trap
    b print
bad_recovery:
    adr x2, wrong_recovery
print:
    mov x3, #0x09000000  /* on-board PL011 UART0 in QEMU virt */
1:
    ldrb w4, [x2], #1
    cbz w4, done
2:
    ldr w5, [x3, #0x18]
    tbnz w5, #5, 2b      /* TXFF: wait until the FIFO has room */
    str w4, [x3]
    b 1b
done:
    dsb sy
    mov w0, #0x0008
    movk w0, #0x8400, lsl #16   /* PSCI SYSTEM_OFF, via HVC */
    hvc #0
3:  wfe                       /* a broken poweroff must fail the host timeout */
    b 3b
.size _start, .-_start

.section .rodata,"a",%progbits
ok: .asciz "DUR214_AARCH64_OK sum=42 divzero=1 overflow=1 recovered=-42\n"
wrong_sum: .asciz "DUR214_AARCH64_FAIL reason=sum\n"
wrong_trap: .asciz "DUR214_AARCH64_FAIL reason=trap\n"
wrong_recovery: .asciz "DUR214_AARCH64_FAIL reason=recovery\n"

.section .bss.stack,"aw",%nobits
.balign 16
.space 0x10000
stack_top:
.section .note.GNU-stack,"",%progbits
