# Sentinel L5 — checked affine scale and mix (experimental)

Profiles `dur3-l5-ir8-checked-affine-macho-arm64-v1` and
`dur3-l5-ir8-checked-affine-elf-x86_64-v1` admit only eight canonical
IR8 expressions over two signed i64 inputs: `(a*k)+b` or `(a*k)-b`
where k is exactly 2, 3, 7 or 10. Mandatory trivial main is included
in inventory but not selected. No arbitrary constant, reassociation,
different grouping, calls, locals, arbitrary shifts, or effects.
First multiplication is checked before addition/subtraction, even
if the final result could be representable after cancellation.

Exact selected machine interval and strict shared object metadata and
relocation checks required. No relocation can target text. ARM64 ABI
X0/X1 inputs, X2 result pointer. k=2 lowers to ADDS X8,X0,X0, the
signed overflow guard of doubling. For 3/7/10, MOVZ W8,k and SMULH
X9,X0,X8 compute signed product high half; low half optimized as:

* 3a = a + (a << 1)
* 7a = (a << 3) - a
* 10a = (a + (a << 2)) << 1

These internal unflagged operations intentionally wrap modulo 2^64,
not independently checked source operations. CMP X9,X8,ASR #63
compares true signed high against sign of low. Equality means
representable signed 64-bit, difference means overflow. B.NE guards
first failure. Mix uses ADDS/SUBS X8,X8,X1, B.VC to success.
Failure MOV W0,1; RET; no store. Success MOV W0,WZR; STR X8,[X2]; RET.

SysV x86-64 ABI RDI/RSI inputs, RDX result pointer. k=2 uses ADD RDI,RDI;
others exact IMUL RAX,RDI,imm8. JO guards first failure. ADD/SUB RDI
or RAX with RSI plus JNO guards second; success stores computed value
before XOR EAX,EAX and RET. Failure MOV EAX,1; RET; no store.

After exact-byte admission an independent decoder reads actual
operands, shift fields, immediate coefficients, high product and
branch targets. Modular affine vectors (coefficient of a, b and
constant term in Z/(2^64)) track the low calculations. ARM signed
high product must be of actual a and exact k, and actual modular
low coefficients must equal (k,0,0) before the sign/high comparison.
This is checked independently of the expected template mapping.
For k=2, decoded doubling is checked to use a twice. The second
checked operation must use validated low result and original b.
Explore three finite symbolic machine paths recording exact ordered
operations, overflow guards, status and stores. Compare independently
constructed source paths: first overflow never executes mix;
both failures status1/no-store; both success status0/one store with
coefficients (k,+1,0) or (k,-1,0). All instructions accounted for.

Supplementary pinned Z3 4.13.3.0 QF_BV tests prove all eight constant
scale/mix cases: modular low identity vs actual signed 128-bit
constant multiplication, signed high vs low sign guard (or signed
doubling flag), widened 65-bit second arithmetic and guarded result.
Eight queries must be UNSAT; these are solver-relative checks.
Runtime machine verifier uses explicit ISA and modular affine model,
not solver availability. This finite scoped proof is not a general
certificate. Ordinary tests alone are not proof.

ABI assumptions: valid return address/stack, valid aligned writable
8-byte result pointer disjoint from code and live stack. Other symbols,
alignment gaps, linked code, unwind semantics, source correctness,
arbitrary pointer validity, interrupts, fuel/trace and whole-program
proof excluded. ARM64 hardware execution is not claimed. Alternative
machine layouts fail closed. Native status does not distinguish
overflow steps; path proof establishes ordering, original VM trap
PC checks first/second arithmetic operation in native test.

Direct CLI:

    python3 tools/genesis/sentinel/sentinel_typed_checked_affine.py input.durir output.o scale3add --target x86_64-linux

Integrated report profiles:
`x86-i64-checked-affine` and `arm64-i64-checked-affine`.
Report VERIFIED remains scoped, certified=false and certificate=null.
Receipt includes modular low coefficient and result coefficients,
plus all three symbolic paths and no-store failure scopes.

Actual LLVM19 regenerated objects on both targets. All 4,464 selected
machine bit mutations, every truncated prefix, malformed IR and
cross-target objects refused; four wrong-polarity tests and two
wrong coefficient tests independently refused (including changing
ARM low 3a to 5a while true high=3a). 936 actual Linux x64 and original
VM pairs compared to independent mathematical integers (391 successes,
432 first-step overflow, 113 second-step overflow), including floor
and ceiling scale bounds, signed endpoints and second arithmetic
bounds. On native failure result canary unchanged and VM exact
first/second trap PC. Only exact trusted fixture objects executed.
