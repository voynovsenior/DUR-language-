// Fixed ABI cases for signed division, remainder and guard paths.
// Exits 1..8 at the first incorrect result/status, 0 on success; no libc.
.text
.globl _start
.macro probe id, callee, a, b, status, result
  mov x0, #\a
  mov x1, #\b
  mov x2, sp
  mov x9, #123
  str x9, [sp]
  bl dur3_\callee
  mov x10, #\id
  cmp w0, #\status
  b.ne .Lbad
  ldr x8, [sp]
  mov x9, #\result
  cmp x8, x9
  b.ne .Lbad
.endm
_start:
  sub sp, sp, #16
  probe 1, divi, -7, 3, 0, -2
  probe 2, remi, -7, 3, 0, -1
  probe 3, remi, 7, -3, 0, 1
  probe 4, divi, 1, 0, 1, 123
  probe 5, divi, 0x8000000000000000, -1, 1, 123
  probe 6, remi, 0x8000000000000000, -1, 1, 123
  probe 7, guard, 0x8000000000000000, 0, 0, 9
  probe 8, mixed, 1, 0, 1, 123
  mov x0, #0
  b .Lexit
.Lbad: mov x0, x10
.Lexit:
  mov x8, #93
  svc #0
