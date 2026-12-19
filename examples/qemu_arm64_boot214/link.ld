OUTPUT_ARCH(aarch64)
ENTRY(_start)
PHDRS { code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); }
SECTIONS {
  . = 0x40080000;
  .text : { KEEP(*(.text.boot)) *(.text .text.*) } :code
  .rodata : { *(.rodata .rodata.*) } :code
  . = ALIGN(0x1000);
  .data : { *(.data .data.*) } :data
  .bss (NOLOAD) : { *(.bss .bss.* COMMON) } :data
  /DISCARD/ : { *(.comment .note* .eh_frame .eh_frame_hdr) }
}
