/* QEMU virt only, no firmware calls to the host filesystem or console. */
.section .text.boot,"ax",%progbits
.balign 16
.globl _start
.type _start, %function
_start:
    mov x22, #0          /* Poweroff attempt latch, callee-saved by DUR. */
    mrs x9, CurrentEL
    cmp x9, #4           /* QEMU boot must use EL1, not EL2/EL3. */
    b.ne bad_level
    msr DAIFSet, #0xf    /* No asynchronous exception handling in this guest. */
    msr SPSel, #1       /* Use SP_EL1; the current-EL SPx vectors start at +0x200. */
    ldr x9, =stack_top
    mov sp, x9
    adr x9, el1_vectors
    msr VBAR_EL1, x9
    isb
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

    /* A real synchronous exception must call DUR and resume here with its
     * result, saved flags, stack and link register. The SVC test protocol
     * permits the function's argument/result and caller-saved scratch regs. */
    mov x20, sp
    mov x19, #0x627
    mov x30, #0x519
    mov x0, #-17
    mov x1, #58
    cmp x0, x0          /* Z = 1, intentionally changed by the handler. */
    .ifdef DUR214_BAD_SVC
    svc #0x0215
    .else
    svc #0x0214
    .endif
svc_return:
    b.ne bad_exception_return
    cmp x0, #41
    b.ne bad_exception_return
    cbnz x1, bad_exception_return
    cmp x19, #0x627
    b.ne bad_exception_return
    cmp x30, #0x519
    b.ne bad_exception_return
    mov x9, sp
    cmp x9, x20
    b.ne bad_exception_return
    mrs x9, DAIF
    cmp x9, #0x3c0
    b.ne bad_exception_return

    adr x2, ok
    b print
bad_level:
    adr x2, wrong_level
    b print
bad_vector:
    cbnz x22, stopped    /* Do not recursively print if PSCI itself faults. */
    adr x2, wrong_vector
    b print
bad_syndrome:
    adr x2, wrong_syndrome
    b print
bad_exception_frame:
    adr x2, wrong_exception_frame
    b print
bad_exception_return:
    adr x2, wrong_exception_return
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
    mov x22, #1
    dsb sy
    mov w0, #0x0008
    movk w0, #0x8400, lsl #16   /* PSCI SYSTEM_OFF, via HVC */
    hvc #0
stopped:
    wfe                         /* A broken poweroff must fail the host timeout. */
    b stopped
.size _start, .-_start

.balign 4
.type handle_svc, %function
handle_svc:
    cbnz x22, stopped
    mrs x9, ESR_EL1
    mov w10, #0x0214
    movk w10, #0x5600, lsl #16 /* EC=0x15 (AArch64 SVC), IL=1, ISS=0x0214. */
    cmp x9, x10
    b.ne bad_syndrome
    mrs x9, ELR_EL1
    adr x10, svc_return
    cmp x9, x10
    b.ne bad_exception_frame
    mrs x9, SPSR_EL1
    and x9, x9, #0x3ff
    cmp x9, #0x3c5       /* Saved mode EL1h; D, A, I, F all masked. */
    b.ne bad_exception_frame

    str x30, [sp, #-16]!
    bl dur_freestanding_v1_boot_sum
    ldr x30, [sp], #16
    cmp x0, #0          /* The successful call clears Z before ERET. */
    eret
.size handle_svc, .-handle_svc

/* All sixteen architectural slots are real branch stubs. Only the synchronous
 * vector from this EL using SP_EL1 admits the one fixed service request. */
.section .vectors,"ax",%progbits
.balign 2048
.type el1_vectors, %object
el1_vectors:
    .rept 4
    b bad_vector
    .balign 128
    .endr
    b handle_svc
    .balign 128
    .rept 11
    b bad_vector
    .balign 128
    .endr
.size el1_vectors, .-el1_vectors

.section .rodata,"a",%progbits
ok: .asciz "DUR214_AARCH64_OK sum=42 divzero=1 overflow=1 recovered=-42 svc=41 el1h=1\n"
wrong_sum: .asciz "DUR214_AARCH64_FAIL reason=sum\n"
wrong_trap: .asciz "DUR214_AARCH64_FAIL reason=trap\n"
wrong_recovery: .asciz "DUR214_AARCH64_FAIL reason=recovery\n"
wrong_level: .asciz "DUR214_AARCH64_FAIL reason=level\n"
wrong_vector: .asciz "DUR214_AARCH64_FAIL reason=vector\n"
wrong_syndrome: .asciz "DUR214_AARCH64_FAIL reason=syndrome\n"
wrong_exception_frame: .asciz "DUR214_AARCH64_FAIL reason=exception-frame\n"
wrong_exception_return: .asciz "DUR214_AARCH64_FAIL reason=exception-return\n"

.section .bss.stack,"aw",%nobits
.balign 16
.space 0x10000
stack_top:
.section .note.GNU-stack,"",%progbits
