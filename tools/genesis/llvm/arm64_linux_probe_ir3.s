// Fixed direct-call tests of lazy IR3 conditional returns, no C runtime.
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
  mov x1, #7
  mov x2, sp
  bl dur3_lazy
  cbnz w0, .Lbad2
  ldr x8, [sp]
  cmp x8, #49
  b.ne .Lbad2

  mov x0, #7
  mov x1, #0x7fffffffffffffff
  mov x2, sp
  bl dur3_lazy
  cbnz w0, .Lbad3
  ldr x8, [sp]
  cmp x8, #49
  b.ne .Lbad3

  mov x0, #0x8000000000000000
  mov x1, #1
  mov x2, sp
  bl dur3_condtrap
  cmp w0, #1
  b.ne .Lbad4
  ldr x8, [sp]
  cmp x8, #49
  b.ne .Lbad4

  mov x0, #0x8000000000000000
  mov x1, #1
  mov x2, sp
  bl dur3_less
  cbnz w0, .Lbad5
  ldr x8, [sp]
  cmp x8, #11
  b.ne .Lbad5

  mov x0, #0
  b .Lexit
.Lbad1: mov x0, #1
  b .Lexit
.Lbad2: mov x0, #2
  b .Lexit
.Lbad3: mov x0, #3
  b .Lexit
.Lbad4: mov x0, #4
  b .Lexit
.Lbad5: mov x0, #5
.Lexit:
  mov x8, #93
  svc #0
