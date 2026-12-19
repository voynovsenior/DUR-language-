/* Verification only: a Linux x86-64 process entry, not a bootloader. */
.text
.global _start
.type _start, @function
_start:
    andq $-16, %rsp
    call check_dur
    movq %rax, %rdi
    movq $60, %rax
    syscall
    ud2
.size _start, .-_start
.section .note.GNU-stack,"",@progbits
