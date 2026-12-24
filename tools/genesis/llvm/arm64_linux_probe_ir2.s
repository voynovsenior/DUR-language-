// Fixed direct-call tests of IR2; no libc and no external side effects.
.text
.globl _start
_start:
  sub sp, sp, #16
  mov x0, sp
  bl dur3_main
  cbnz w0, .Lbad1
  ldr x8, [sp]
  cmp x8, #49
  b.ne .Lbad1

  mov x0, #0x7fffffffffffffff
  mov x1, #1
  mov x2, sp
  bl dur3_chained
  cmp w0, #1
  b.ne .Lbad2
  ldr x8, [sp]
  cmp x8, #49
  b.ne .Lbad2

  mov x0, #7
  mov x1, #8
  mov x2, sp
  bl dur3_reverse
  cbnz w0, .Lbad3
  ldr x8, [sp]
  cmp x8, #1
  b.ne .Lbad3

  mov x0, #0x8000000000000000
  mov x1, sp
  bl dur3_unused
  cmp w0, #1
  b.ne .Lbad4
  ldr x8, [sp]
  cmp x8, #1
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
