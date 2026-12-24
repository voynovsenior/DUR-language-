// Fixed direct-call ABI cases for both sides of a nested decision tree.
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
  probe 1, tree, -2, -3, 0, 6
  probe 2, tree, -2, 3, 0, -5
  probe 3, tree, 2, 0, 0, 42
  probe 4, tree, 2, 3, 0, 5
  probe 5, tree, 0x7fffffffffffffff, 1, 1, 123
  probe 6, guard, 0, 0x7fffffffffffffff, 0, 9
  probe 7, guard, 1, 0x7fffffffffffffff, 1, 123
  probe 8, guard, 5, 2, 0, -2
  mov x0, #0
  b .Lexit
.Lbad: mov x0, x10
.Lexit:
  mov x8, #93
  svc #0
