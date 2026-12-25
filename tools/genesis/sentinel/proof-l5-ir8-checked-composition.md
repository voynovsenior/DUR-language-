# Sentinel L5 — ordered checked arithmetic composition (experimental)

Profiles `dur3-l5-ir8-checked-composition-macho-arm64-v1` and
`dur3-l5-ir8-checked-composition-elf-x86_64-v1` admit exactly four
canonical IR8 expressions with three signed i64 inputs:

* (a + b) + c
* (a + b) - c
* (a - b) + c
* (a - b) - c

Each step is checked in order; an overflowing first step traps even if
reassociation or cancellation could produce a representable final sum.
Every other function must match this inventory shape except mandatory
trivial main (not selected). No multiplication, division, shifts,
different grouping, arbitrary conditions, calls, locals or effects.

Exact selected machine interval and strict shared object metadata and
relocation checks required. No relocation can target text. In ARM64
selected 36-byte symbol, ADDS/SUBS X8,X0,X1 computes first value and
flags. B.VS from byte 4 targets byte 16 failure; otherwise second
ADDS/SUBS X8,X8,X2 at byte 8. B.VC from byte 12 targets byte 24 success;
otherwise failure. Failure MOV W0,1; RET; no store. Success MOV W0,WZR;
STR X8,[X3]; RET. SysV x86-64 selected 22-byte symbol, ADD/SUB RDI,RSI
then JO rel8=5 from byte 3 to byte 10 failure, else ADD/SUB RDI,RDX
at byte 5. JNO rel8=6 from byte 8 goes to byte 16 success, otherwise
failure. Failure MOV EAX,1; RET; no store. Success MOV [RCX],RDI;
XOR EAX,EAX; RET.

After exact-byte admission an independent decoder reads actual
operands, ADD/SUB opcode, signed overflow branch polarity and relative
target. Every branch must target an exact forward instruction start.
Explore all three finite symbolic machine paths, recording ordered
arithmetic, flag guards, status and stores. Compare with independently
constructed source paths: first overflow suppresses second step;
second overflow takes failure; both failures status1/no-store; both
successful steps status0/one store of nested ordered result. All
instructions must be accounted for. The native status code itself
does not identify which step overflowed; the path proof establishes
the ordering, and original VM supplies trap PC for the native tests.

Each signed ADD/SUB is modeled as a two's-complement 64-bit result
and signed overflow flag: ADD overflows iff operands share sign and
result differs in sign; SUB iff operand signs differ and result
sign differs from minuend. Independent supplementary pinned Z3
4.13.3.0 QF_BV tests compare this sign-bit guard against exact signed
65-bit widened arithmetic for each ordered path and all input
bit patterns. Four queries must be UNSAT; ordinary tests alone are
not proof. The runtime checker relies on the explicit ISA flag model
and standard overflow lemma, not Z3 availability. Solver results are
solver-relative, not certificates. Deliberately wrong branch polarity
with the byte check fault simulated is rejected by decoded path proof.

ABI assumptions: valid return address/stack, valid aligned writable
8-byte result pointer disjoint from code and live stack. Other symbols,
alignment gaps, linked code, unwind semantics, source correctness,
arbitrary memory/pointer validity, interrupts, fuel/trace and
whole-program proof excluded. ARM64 hardware execution is not claimed.
No general certificate. Alternative machine layouts fail closed.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_checked_composition.py input.durir output.o addadd --target x86_64-linux

Integrated report profiles:
`x86-i64-checked-composition` and `arm64-i64-checked-composition`.
Report VERIFIED remains scoped, certified=false and certificate=null.
Receipt records all three symbolic paths and no-store failure scopes.

Actual LLVM19 regenerated objects on both targets. All 1,856 selected
machine bit mutations, every truncated prefix, malformed IR and
cross-target objects refused; four wrong-polarity tests independently
refused. 2,916 actual Linux x64 and original VM triples compared to
independent mathematical integers (1,720 successes, 720 first-step
overflow, 476 second-step overflow). On native failure result canary
must remain unchanged, and VM must trap with the exact first/second
arithmetic PC. Only exact trusted fixture objects are executed.
