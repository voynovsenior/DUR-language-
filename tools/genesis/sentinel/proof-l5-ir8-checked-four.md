# Sentinel L5 — three ordered checked arithmetic steps (experimental)

Profiles `dur3-l5-ir8-checked-four-macho-arm64-v1` and
`dur3-l5-ir8-checked-four-elf-x86_64-v1` admit exactly eight canonical
IR8 expressions over four signed i64 inputs: `((a op1 b) op2 c) op3 d`
where each operator is add or sub. Mandatory trivial main is included
in inventory but not selected. No arbitrary arithmetic, regrouping,
multiply, divide, shifts, branches, calls, locals or effects.
Overflow at any step traps, even if a later arithmetic operation
could cancel it. Earlier overflow suppresses every later operation.

Exact selected machine interval and strict shared object metadata and
relocation checks required. No relocation can target text. ARM64
selected 44-byte symbol: ADDS/SUBS X8,X0,X1 at 0, B.VS from 4 to 24;
ADDS/SUBS X8,X8,X2 at 8, B.VS from 12 to 24; ADDS/SUBS X8,X8,X3
at 16, B.VC from 20 to 32. Failure MOV W0,1; RET; no store.
Success MOV W0,WZR; STR X8,[X4]; RET. SysV x86-64 selected 27-byte
symbol: ADD/SUB RDI,RSI at 0, JO rel8=10 from 3 to 15; ADD/SUB
RDI,RDX at 5, JO rel8=5 from 8 to 15; ADD/SUB RDI,RCX at 10,
JNO rel8=6 from 13 to 21. Failure MOV EAX,1; RET; no store.
Success MOV [R8],RDI; XOR EAX,EAX; RET.

After exact-byte admission decode actual opcode, register operands,
signed overflow polarity and relative branch targets. All targets
must be exact forward instruction starts. Explore all four finite
symbolic machine paths recording ordered arithmetic, overflow guards,
status and stores. Compare independently constructed source paths:
first/second/third overflow must return status1/no-store and not
execute subsequent arithmetic; all three successes write exactly one
ordered result and return status0. All instructions accounted for.
Native failure status itself does not distinguish which step
overflowed; the path proof establishes ordering, original VM trap PC
establishes first/second/third arithmetic operation in native test.

Each signed ADD/SUB is modeled as a two's-complement 64-bit result
and signed overflow flag: ADD overflows iff both operand signs
agree and result differs; SUB iff operand signs differ and result
sign differs from minuend. Independent supplementary pinned Z3
4.13.3.0 QF_BV tests compare sign-bit overflow guards against exact
signed 65-bit widened arithmetic for each ordered path and all
input bit patterns. Eight queries must be UNSAT; ordinary tests
alone are not proof. Runtime machine checker relies on stated ISA
semantics, explicit decoded path model and standard overflow lemma,
not Z3 availability. Solver results are solver-relative. Wrong
branch polarities in all three stages are refused by decoded path
proof even when byte matching is hypothetically faulty.

ABI assumptions: valid return address/stack, valid aligned writable
8-byte result pointer disjoint from code and live stack. Other symbols,
alignment gaps, linked code, unwind semantics, source correctness,
arbitrary pointer validity, interrupts, fuel/trace and whole-program
proof excluded. ARM64 hardware execution is not claimed. No general
certificate. Alternative machine layouts fail closed.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_checked_four.py input.durir output.o aaa --target x86_64-linux

Integrated report profiles:
`x86-i64-checked-four` and `arm64-i64-checked-four`.
Report VERIFIED remains scoped, certified=false and certificate=null.
Receipt records all four symbolic paths and no-store failure scopes.

Actual LLVM19 regenerated objects on both targets. All 4,544 selected
machine bit mutations, every truncated prefix, malformed IR and
cross-target objects refused; six simulated wrong-polarity tests
independently refused. 5,000 actual Linux x64 and original VM input
quadruples compared against independent mathematical integers (2,391
successes, 1,200 first-step overflow, 780 second-step overflow, 629
third-step overflow). On native failure result canary unchanged and
VM trap PC exactly 2,4,6. Only exact trusted fixture objects executed.
