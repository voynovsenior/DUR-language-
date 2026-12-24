// Fixed benign numerical tests against the trusted ARM64 ELF fixture.
// Each case initializes output and adjacent sentinels. An arithmetic
// failure must return 1 and preserve output; success returns 0.
.text
.globl _start
.macro probe id, callee, a, b, status, result
  mov x0,#\a
  mov x1,#\b
  add x2,sp,#8
  mov x9,#123
  str x9,[sp]
  str x9,[sp,#8]
  str x9,[sp,#16]
  bl dur3_\callee
  mov x10,#\id
  cmp w0,#\status
  b.ne .Lbad
  ldr x8,[sp,#8]
  mov x9,#\result
  cmp x8,x9
  b.ne .Lbad
  mov x9,#123
  ldr x8,[sp]
  cmp x8,x9
  b.ne .Lbad
  ldr x8,[sp,#16]
  cmp x8,x9
  b.ne .Lbad
.endm
_start:
  sub sp,sp,#32
  probe 1,left_shift,-1,63,0,0x8000000000000000
  probe 2,left_shift,1,63,1,123
  probe 3,left_shift,0,63,0,0
  probe 4,left_shift,0x8000000000000000,0,0,0x8000000000000000
  probe 5,left_shift,0x8000000000000000,1,1,123
  probe 6,left_shift,0x7fffffffffffffff,1,1,123
  probe 7,left_shift,-2,62,0,0x8000000000000000
  probe 8,left_shift,-3,62,1,123
  probe 9,left_shift,2,-1,1,123
  probe 10,left_shift,0,64,1,123
  probe 11,left_shift,0,0x8000000000000000,1,123
  probe 12,right_shift,-1,63,0,-1
  probe 13,right_shift,0x8000000000000000,63,0,-1
  probe 14,right_shift,0x7fffffffffffffff,63,0,0
  probe 15,right_shift,-3,1,0,-2
  probe 16,right_shift,0x8000000000000000,0,0,0x8000000000000000
  probe 17,right_shift,0,-1,1,123
  probe 18,right_shift,0,64,1,123
  probe 19,right_shift,0,0x7fffffffffffffff,1,123
  probe 20,right_shift,5,1,0,2
  mov x0,#0
  b .Lexit
.Lbad: mov x0,x10
.Lexit:
  mov x8,#93
  svc #0
