# Sentinel L5 — ordered checked multiply composition (experimental)

Profiles `dur3-l5-ir8-mul-composition-macho-arm64-v1` and
`dur3-l5-ir8-mul-composition-elf-x86_64-v1` independently admit exactly
five canonical IR8 expressions with three signed i64 inputs:

* (a * b) + c
* (a * b) - c
* (a * b) * c
* (a + b) * c
* (a - b) * c

Every step is checked in order. Even if cancellation or multiplication
by zero would produce a representable final answer, first-step overflow
must trap and suppress the second step. Mandatory trivial main is
not selected. All other functions must follow admitted shapes. No
different grouping, arbitrary arithmetic, calls, locals, division or
effects. Exact selected machine interval, strict shared object metadata
and relocation checks; no text relocation.

ARM64 ABI: X0/X1/X2 inputs; X3 output pointer. Exact LLVM19 code uses
ADDS/SUBS for the add/sub step with VS/VC guard. Signed multiply
uses MUL (low 64 bits), SMULH (high 64 bits), and CMP of high against
low arithmetic shift right by 63, followed by EQ/NE. Exact decoder
checks operands of actual MUL and SMULH instructions refer to the
same symbolic signed product; CMP must use that matching high and
low pair. Upper half equals sign replication of low iff the signed
128-bit product fits signed 64; equality means no overflow. A
nonmatching high operand or comparison is rejected even if the
expected-byte match is hypothetically faulty. Success stores low
result once/status0. Either overflow returns status1/no-store.
Two consecutive multiplies use X9/X8 for second low/high respectively.

SysV x86-64 ABI: RDI/RSI/RDX inputs; RCX output pointer. Exact ADD/SUB
and two-operand IMUL RDI,RSI or RDI,RDX followed by JO/JNO. IMUL
truncated signed product and OF=CF according to representability
of signed full product; only OF interpreted in this profile. Both
overflow branches return status1 without output store; both successful
steps store result to [RCX], clear EAX and return. Every relative
branch displacement and complete symbol interval is checked.

After exact-byte admission decode actual opcode/operand fields and
branch targets. Explore three finite symbolic machine paths, recording
operations, signed-overflow guards, ABI status, stores and terminal
return. Compare against source paths: first overflow never executes
second step; first/second overflow each status1/no-store; both success
status0/one store of nested ordered result. All instructions accounted
for. Guard class must match actual signed add/sub flags (V/OF) or
product compare Z (ARM EQ/NE). The native status code itself does not
identify which step overflowed; the path proof establishes ordering,
and original VM identifies trap PC in tests.

Supplementary pinned Z3 4.13.3.0 checks sign-based add/sub overflow
against 65-bit widened arithmetic and the high-half vs sign-extended
low representability condition for an **arbitrary 128-bit product**
value per multiply. The product abstraction overapproximates every
actual signed product; it proves the guard lemma and three ordered
guard cases independently of the multiplier implementation, not the
construction of full 128-bit multiplication. Exact signed MUL/SMULH/
IMUL semantics and matching actual operands remain explicit proof
premises. Direct full-width multiplication bit-blasting on one
initial composition returned UNKNOWN at timeout; no UNSAT claim is
made for that query. The supplementary solver checks are solver-
relative. Runtime machine checker relies on stated ISA semantics,
symbolic decoded paths and the overflow lemma, not solver availability.
No certificate.

ABI assumptions: valid return address/stack, valid aligned writable
8-byte output disjoint from code and live stack. Other symbols,
alignment gaps, linked code, unwind semantics, source correctness,
arbitrary pointer validity, interrupts, fuel/trace and whole-program
proof excluded. ARM64 hardware execution is not claimed. Alternative
machine layouts fail closed.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_mul_composition.py input.durir output.o muladd --target x86_64-linux

Integrated report profiles:
`x86-i64-mul-composition` and `arm64-i64-mul-composition`.
Report VERIFIED remains scoped, certified=false and certificate=null.

Actual LLVM19 regenerated objects on both targets. All 2,752 selected
machine bit mutations, every truncated prefix, malformed IR and
cross-target objects refused; four wrong-polarity tests and a
mismatched high-product operand independently refused. 6,655 actual
Linux x64 and original VM triples compared to independent mathematical
integers (3,824 successes, 1,518 first-step overflow, 1,313 second-step
overflow), including signed endpoints, sqrt(i64::MAX) bounds and
multiplication by zero. On native failure result canary unchanged;
VM first/second trap PC matches independently computed step.
Only exact trusted fixture objects are executed.
