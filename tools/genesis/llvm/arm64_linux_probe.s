// Freestanding Linux ARM64 smoke with no libc. Link with the generated fixture object.
// The exit status identifies the first failed case; no host files or network are used.
.text
.globl _start
_start:
  sub sp, sp, #16
  mov x0, #6
  mov x1, #7
  mov x2, sp
  bl dur3_product
  cbnz w0, .Lbad1
  ldr x8, [sp]
  cmp x8, #42
  b.ne .Lbad1

  mov x0, #0x8000000000000000
  mov x1, sp
  bl dur3_opposite
  cmp w0, #1
  b.ne .Lbad2
  ldr x8, [sp]
  cmp x8, #42
  b.ne .Lbad2

  mov x0, #0x7fffffffffffffff
  mov x1, #1
  mov x2, sp
  bl dur3_cancel
  cmp w0, #1
  b.ne .Lbad3
  ldr x8, [sp]
  cmp x8, #42
  b.ne .Lbad3

  mov x0, #8
  mov x1, #3
  mov x2, sp
  bl dur3_nested
  cbnz w0, .Lbad4
  ldr x8, [sp]
  cmp x8, #55
  b.ne .Lbad4

  mov x0, #0
  b .Lexit
.Lbad1: mov x0, #1
  b .Lexit
.Lbad2: mov x0, #2
  b .Lexit
.Lbad3: mov x0, #3
  b .Lexit
.Lbad4: mov x0, #4
.Lexit:
  mov x8, #93
  svc #0
