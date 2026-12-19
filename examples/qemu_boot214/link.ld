OUTPUT_FORMAT(elf64-x86-64)
ENTRY(_start)
PHDRS {
    code PT_LOAD FLAGS(5);
    data PT_LOAD FLAGS(6);
}
SECTIONS {
    . = 0x00100000;
    __load_start = .;
    .multiboot : { KEEP(*(.multiboot)) } :code
    .text ALIGN(16) : { *(.text.boot) *(.text .text.*) } :code
    .rodata ALIGN(16) : { *(.rodata.boot) *(.rodata .rodata.*) } :code
    .data ALIGN(16) : {
        *(.data .data.*)
        /* Ensure the flat file includes any alignment before __load_end. */
        BYTE(0);
    } :data
    __load_end = .;
    .bss ALIGN(4096) (NOLOAD) : { *(.bss.boot) *(.bss .bss.*) *(COMMON) } :data
    __image_end = .;
    ASSERT(SIZEOF(.multiboot) == 32, "invalid Multiboot header size")
    ASSERT(ADDR(.multiboot) == __load_start, "Multiboot header must be first")
    ASSERT(__image_end <= 0x200000, "kernel exceeds identity-mapped memory")
    /DISCARD/ : { *(.comment) *(.eh_frame .eh_frame_hdr) *(.note .note.*) *(.llvm_addrsig) }
}
