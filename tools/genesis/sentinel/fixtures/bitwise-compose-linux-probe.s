// Fixed direct calls to trusted LLVM-generated ARM64 ELF. Execution controls
// are separate from the machine proof of the Mach-O selected intervals.
.text
.globl _start
.macro binary id, fn, a, b, want
  mov x0,#\a
  mov x1,#\b
  mov x2,sp
  mov x9,#123
  str x9,[sp]
  bl dur3_\fn
  mov x10,#\id
  cbnz w0,.Lbad
  ldr x8,[sp]
  mov x9,#\want
  cmp x8,x9
  b.ne .Lbad
.endm
_start:
  sub sp,sp,#16
  binary 1,and_not,-5,6,-7
  binary 2,or_not,-5,6,-5
  binary 3,xor_not,-5,6,2
  binary 4,nand_bits,-5,6,-3
  binary 5,simplify,0x8000000000000000,-1,-1
  mov x0,#0x8000000000000000
  mov x1,sp
  bl dur3_twice_not
  mov x10,#6
  cbnz w0,.Lbad
  ldr x8,[sp]
  mov x9,#0x8000000000000000
  cmp x8,x9
  b.ne .Lbad
  mov x0,#-5
  mov x1,#6
  mov x2,#-3
  mov x3,sp
  bl dur3_mix_three
  mov x10,#7
  cbnz w0,.Lbad
  ldr x8,[sp]
  mov x9,#6
  cmp x8,x9
  b.ne .Lbad
  mov x0,#0
  b .Lexit
.Lbad: mov x0,x10
.Lexit:
  mov x8,#93
  svc #0
