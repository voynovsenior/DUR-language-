/* QEMU virt only, no firmware calls to the host filesystem or console. */
.equ GICD, 0x08000000
.equ GICC, 0x08010000
.equ TIMER_IRQ, 27
.equ TIMER_BIT, (1 << TIMER_IRQ)
.equ GICD_ISENABLER0, 0x100
.equ GICD_ICENABLER0, 0x180
.equ GICD_ISPENDR0, 0x200
.equ GICD_ICPENDR0, 0x280
.equ GICD_ISACTIVER0, 0x300
.equ GICD_IPRIORITYR0, 0x400
.equ GICC_PMR, 0x004
.equ GICC_IAR, 0x00c
.equ GICC_EOIR, 0x010

.section .text.boot,"ax",%progbits
.balign 16
.globl _start
.type _start, %function
_start:
    mov x22, #0          /* Poweroff attempt latch, callee-saved by DUR. */
    mrs x9, CurrentEL
    cmp x9, #4           /* QEMU boot must use EL1, not EL2/EL3. */
    b.ne bad_level
    msr DAIFSet, #0xf    /* Keep interrupts masked until the timer probe. */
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

    /* Prepare the one local GICv2 PPI while interrupts are still masked. */
    adr x11, timer_count
    str wzr, [x11]
    msr CNTV_CTL_EL0, xzr
    isb
    mov x9, #GICD
    mov x10, #GICC
    str wzr, [x9]
    str wzr, [x10]
    mov w12, #TIMER_BIT
    str w12, [x9, #GICD_ICENABLER0]
    str w12, [x9, #GICD_ICPENDR0]
    mov w13, #0x80        /* IRQ priority */
    strb w13, [x9, #(GICD_IPRIORITYR0 + TIMER_IRQ)]
    str w12, [x9, #GICD_ISENABLER0]
    mov w13, #0xff        /* Admit the priority above. */
    str w13, [x10, #GICC_PMR]
    mov w13, #1
    str w13, [x9]
    str w13, [x10]
    dsb sy

    /* About 10 ms until the compare, and about 500 ms maximum guest wait. */
    mrs x12, CNTFRQ_EL0
    cbz x12, bad_timer
    mrs x13, CNTVCT_EL0
    mov x14, #100
    udiv x15, x12, x14
    add x15, x13, x15
    msr CNTV_CVAL_EL0, x15
    add x14, x13, x12, lsr #1
    .ifndef DUR214_NO_TIMER
    mov x12, #1
    msr CNTV_CTL_EL0, x12
    .endif
    isb

    mov x0, #0x107
    mov x1, #0x209
    mov x2, #0x30b
    mov x3, #0x40d
    mov x20, sp
    msr DAIFClr, #2      /* Unmask IRQ only. */
    isb
wait_for_timer:
    ldr w12, [x11]
    cbnz w12, audit_timer
    mrs x13, CNTVCT_EL0
    cmp x13, x14
    b.lo wait_for_timer
audit_timer:
    msr DAIFSet, #2
    isb
    ldr w12, [x11]       /* Count a real interrupt delivered at the deadline. */
    cbz w12, timer_timeout
    cmp w12, #1
    b.ne bad_timer
    cmp x0, #0x107
    b.ne bad_timer_return
    cmp x1, #0x209
    b.ne bad_timer_return
    cmp x2, #0x30b
    b.ne bad_timer_return
    cmp x3, #0x40d
    b.ne bad_timer_return
    mov x12, sp
    cmp x12, x20
    b.ne bad_timer_return
    mrs x12, DAIF
    cmp x12, #0x3c0
    b.ne bad_timer_return

    mrs x12, CNTV_CTL_EL0
    tbnz x12, #0, bad_timer_quiesce
    ldr w12, [x9, #GICD_ISACTIVER0]
    tbnz w12, #TIMER_IRQ, bad_timer_quiesce
    ldr w12, [x9, #GICD_ISPENDR0]
    tbnz w12, #TIMER_IRQ, bad_timer_quiesce
    str wzr, [x10]
    str wzr, [x9]
    dsb sy

    /* The interrupt must not perturb later calls through the same ABI. */
    mov x0, #17
    mov x1, #25
    bl dur_freestanding_v1_boot_sum
    cmp x0, #42
    b.ne bad_timer_return
    cbnz x1, bad_timer_return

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
timer_timeout:
    adr x2, wrong_timer_timeout
    b print
bad_timer:
    adr x2, wrong_timer
    b print
bad_timer_return:
    adr x2, wrong_timer_return
    b print
bad_timer_quiesce:
    adr x2, wrong_timer_quiesce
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

/* Interrupts are not ordinary function calls. Preserve every clobbered GPR
 * and use ERET; no C/DUR call or SIMD state is involved in this handler. */
.balign 4
.type handle_timer, %function
handle_timer:
    cbnz x22, stopped
    stp x0, x1, [sp, #-32]!
    stp x2, x3, [sp, #16]
    mrs x2, SPSR_EL1
    and x2, x2, #0x3ff
    cmp x2, #0x345       /* Exception from EL1h with IRQ unmasked only. */
    b.ne bad_timer
    mov x0, #GICC
    ldr w1, [x0, #GICC_IAR]
    and w2, w1, #0x3ff
    cmp w2, #TIMER_IRQ
    b.ne bad_timer
    mov x2, #GICD
    ldr w3, [x2, #GICD_ISACTIVER0]
    tbz w3, #TIMER_IRQ, bad_timer
    mrs x2, CNTV_CTL_EL0
    tbz x2, #0, bad_timer
    tbnz x2, #1, bad_timer
    tbz x2, #2, bad_timer

    /* Deassert the level source before EOI. Keep the full acknowledge token. */
    msr CNTV_CTL_EL0, xzr
    isb
    dsb sy
    .ifndef DUR214_NO_EOI
    str w1, [x0, #GICC_EOIR]
    dsb sy
    .endif
    adr x2, timer_count
    ldr w3, [x2]
    cbnz w3, bad_timer
    mov w3, #1
    str w3, [x2]
    ldp x2, x3, [sp, #16]
    ldp x0, x1, [sp], #32
    eret
.size handle_timer, .-handle_timer

/* All sixteen architectural slots are real branch stubs. The current-EL SPx
 * synchronous vector admits the fixed SVC, and its IRQ vector the one timer. */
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
    b handle_timer
    .balign 128
    .rept 10
    b bad_vector
    .balign 128
    .endr
.size el1_vectors, .-el1_vectors

.section .rodata,"a",%progbits
ok: .asciz "DUR214_AARCH64_OK sum=42 divzero=1 overflow=1 recovered=-42 svc=41 el1h=1 timer_irq=27 count=1\n"
wrong_sum: .asciz "DUR214_AARCH64_FAIL reason=sum\n"
wrong_trap: .asciz "DUR214_AARCH64_FAIL reason=trap\n"
wrong_recovery: .asciz "DUR214_AARCH64_FAIL reason=recovery\n"
wrong_level: .asciz "DUR214_AARCH64_FAIL reason=level\n"
wrong_vector: .asciz "DUR214_AARCH64_FAIL reason=vector\n"
wrong_syndrome: .asciz "DUR214_AARCH64_FAIL reason=syndrome\n"
wrong_exception_frame: .asciz "DUR214_AARCH64_FAIL reason=exception-frame\n"
wrong_exception_return: .asciz "DUR214_AARCH64_FAIL reason=exception-return\n"
wrong_timer_timeout: .asciz "DUR214_AARCH64_FAIL reason=timer-timeout\n"
wrong_timer: .asciz "DUR214_AARCH64_FAIL reason=timer-irq\n"
wrong_timer_return: .asciz "DUR214_AARCH64_FAIL reason=timer-return\n"
wrong_timer_quiesce: .asciz "DUR214_AARCH64_FAIL reason=timer-quiesce\n"

.section .bss.irq,"aw",%nobits
.balign 4
timer_count: .space 4

.section .bss.stack,"aw",%nobits
.balign 16
.space 0x10000
stack_top:
.section .note.GNU-stack,"",%progbits
