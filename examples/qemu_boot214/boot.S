/* Multiboot v1 starts this fixture in 32-bit protected mode.
 * Only fixed QEMU virtual hardware is supported. There is no boot menu,
 * external interrupt handler or OS runtime. The guest exits using ISA debug-exit.
 */
.set MB_MAGIC, 0x1badb002
.set MB_FLAGS, 0x00010000 /* Explicit physical addresses for a flat image. */
.set MB_BOOT_MAGIC, 0x2badb002
.set SOFTWARE_VECTOR, 0x30
.section .multiboot,"a",@progbits
.balign 4
multiboot_header:
    .long MB_MAGIC
    .long MB_FLAGS
    .long -(MB_MAGIC + MB_FLAGS)
    .long multiboot_header
    .long __load_start
    .long __load_end
    .long __image_end
    .long _start

.section .text.boot,"ax",@progbits
.code32
.globl _start
.type _start,@function
_start:
    cli
    cld
    cmpl $MB_BOOT_MAGIC, %eax
    jne bad_entry
    /* Map [0, 2 MiB) read/write, including this image and its stack.
     * The linker bounds the image and the Multiboot loader clears BSS.
     */
    movl $(pdpt + 3), pml4
    movl $(page_directory + 3), pdpt
    movl $0x83, page_directory /* present | writable | large page */
    movl $pml4, %eax
    movl %eax, %cr3

    movl %cr4, %eax
    orl $((1 << 5) | (1 << 9) | (1 << 10)), %eax /* PAE, OSFXSR, OSXMMEXCPT */
    movl %eax, %cr4
    movl $0xc0000080, %ecx /* EFER */
    rdmsr
    orl $(1 << 8), %eax /* LME */
    wrmsr
    lgdt gdt_pointer
    movl %cr0, %eax
    andl $~((1 << 2) | (1 << 3)), %eax /* clear EM and TS */
    orl $((1 << 31) | (1 << 1)), %eax /* paging and MP */
    movl %eax, %cr0
    ljmp $0x08, $long_entry

bad_entry:
    movw $0xf4, %dx
    movl $0x12, %eax
    outl %eax, %dx
1:  hlt
    jmp 1b

.code64
long_entry:
    movw $0x10, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    leaq stack_top(%rip), %rsp
    andq $-16, %rsp
    xorq %rbp, %rbp

    movl $0xc0000080, %ecx
    rdmsr
    testl $(1 << 10), %eax /* EFER.LMA */
    jz bad_guest
    pushfq
    popq %rax
    testq $(1 << 9), %rax /* IF must remain clear. */
    jnz bad_guest

    cmpq $0, scratch(%rip)
    jne bad_guest
    movabsq $0x2196d725a9407eb3, %rax
    movq %rax, scratch(%rip)

    /* One present ring-0 interrupt gate and no IST switch. This checks
     * only software dispatch and IRETQ, not external interrupt delivery.
     */
    cmpq $0, vector_hits(%rip)
    jne bad_guest
    leaq software_interrupt(%rip), %rax
    leaq idt + SOFTWARE_VECTOR * 16(%rip), %rdi
    movw %ax, (%rdi)
    movw $0x08, 2(%rdi)
    movw $0x8e00, 4(%rdi)
    shrq $16, %rax
    movw %ax, 6(%rdi)
    shrq $16, %rax
    movl %eax, 8(%rdi)
    movl $0, 12(%rdi)
    lidt idt_pointer(%rip)
    int $SOFTWARE_VECTOR
    cmpq $1, vector_hits(%rip)
    jne bad_guest
    pushfq
    popq %rax
    testq $(1 << 9), %rax
    jnz bad_guest

    movl $41, %edi
    movl $1, %esi
    call dur_freestanding_v1_boot_sum
    cmpq $42, %rax
    jne bad_guest
    testq %rdx, %rdx
    jne bad_guest

    movl $1, %edi
    xorl %esi, %esi
    call dur_freestanding_v1_boot_divide
    testq %rax, %rax
    jne bad_guest
    cmpq $1, %rdx
    jne bad_guest

    movabsq $0x2196d725a9407eb3, %rax
    cmpq %rax, scratch(%rip)
    jne bad_guest
    pushfq
    popq %rax
    testq $(1 << 9), %rax
    jnz bad_guest

    leaq good_message(%rip), %rsi
    call debug_write
    movl $0x10, %eax
    jmp guest_exit

bad_guest:
    leaq bad_message(%rip), %rsi
    call debug_write
    movl $0x11, %eax

guest_exit:
    movw $0xf4, %dx
    outl %eax, %dx
2:  hlt
    jmp 2b

software_interrupt:
    incq vector_hits(%rip)
    iretq

debug_write:
    movw $0xe9, %dx
3:  lodsb
    testb %al, %al
    jz 4f
    outb %al, %dx
    jmp 3b
4:  ret
.size _start, .-_start

.section .rodata.boot,"a",@progbits
.balign 8
gdt:
    .quad 0x0000000000000000
    .quad 0x00af9a000000ffff /* long-mode code */
    .quad 0x00cf92000000ffff /* data */
gdt_end:
gdt_pointer:
    .word gdt_end - gdt - 1
    .long gdt
.balign 8
idt_pointer:
    .word idt_end - idt - 1
    .quad idt
good_message:
    .asciz "DUR214_QEMU_BOOT_OK sum=42 trap=1 if=0 swint=1\n"
bad_message:
    .asciz "DUR214_QEMU_BOOT_FAIL\n"

.section .bss.boot,"aw",@nobits
.balign 4096
pml4:
    .skip 4096
pdpt:
    .skip 4096
page_directory:
    .skip 4096
.balign 16
scratch:
    .skip 8
vector_hits:
    .skip 8
.balign 16
idt:
    .skip (SOFTWARE_VECTOR + 1) * 16
idt_end:
.balign 16
stack_bottom:
    .skip 16384
stack_top:

.section .note.GNU-stack,"",@progbits
