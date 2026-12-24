// Fixed direct-call tests of trusted cross-generated Linux ARM64 bitwise leaves.
// These are empirical execution controls, never a proof of the Mach-O object.
.text
.globl _start
.macro binary id, callee, a, b, want
  mov x0,#\a
  mov x1,#\b
  mov x2,sp
  mov x9,#123
  str x9,[sp]
  bl dur3_\callee
  mov x10,#\id
  cbnz w0,.Lbad
  ldr x8,[sp]
  mov x9,#\want
  cmp x8,x9
  b.ne .Lbad
.endm
.macro unary id, callee, a, want
  mov x0,#\a
  mov x1,sp
  mov x9,#123
  str x9,[sp]
  bl dur3_\callee
  mov x10,#\id
  cbnz w0,.Lbad
  ldr x8,[sp]
  mov x9,#\want
  cmp x8,x9
  b.ne .Lbad
.endm
_start:
  sub sp,sp,#16
  binary 1,and_bits,-5,6,2
  binary 2,and_bits,0x8000000000000000,-1,0x8000000000000000
  binary 3,or_bits,-5,6,-1
  binary 4,or_bits,0x8000000000000000,1,0x8000000000000001
  binary 5,xor_bits,-5,6,-3
  binary 6,xor_bits,-1,-1,0
  unary 7,not_bits,0,-1
  unary 8,not_bits,0x8000000000000000,0x7fffffffffffffff
  mov x0,#0
  b .Lexit
.Lbad: mov x0,x10
.Lexit:
  mov x8,#93
  svc #0
