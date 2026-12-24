# Independent audit of the narrow IR5 signed division/remainder templates

Scope: baseline ARM64 Mach-O **relocatable object**, direct `arg 0; arg 1; div/rem` IR5 functions with two i64 arguments, checked scalar ABI. No proof of compiler source lowering, object linking, native execution, arbitrary IR5 control flow or compound arithmetic. The result below is a human-reviewed finite-path and integer-algebra derivation, not a proof assistant certificate. The checked machine ABI returns 0 (success) or 1 (arithmetic fault); IR's distinction between zero divisor and overflow is not preserved by that status alone.

## Independent observation

The input fixture `divrem.o` SHA-256 was
`454f5bfbe34553217e1cb5daf529169a1fe6ab9fba09ec9528854717a66edf3f`.
Running LLVM 19 `llvm-objdump -d` produced these two paths. The offset is relative to each symbol entry; words are read little-endian from the object, not inferred from LLVM IR.

| offset | quotient word | remainder word | instruction |
| ---: | --- | --- | --- |
| 0 | d2f00009 | d2f00009 | MOVZ X9,#0x8000,LSL #48 |
| 4 | aa0003e8 | aa0003e8 | MOV X8,X0 |
| 8 | eb09001f | eb09001f | CMP X0,X9 |
| 12 | 52800020 | 52800020 | MOV W0,#1 |
| 16 | ba410820 | ba410820 | CCMN X1,#1,#0,EQ |
| 20 | 1a9f17e9 | 1a9f17e9 | CSET W9,EQ |
| 24 | b40000a1 | b40000c1 | CBZ X1, final RET |
| 28 | 35000089 | 350000a9 | CBNZ W9, final RET |
| 32 | 9ac10d08 | 9ac10d09 | SDIV X8 or X9,X8,X1 |
| 36 | 2a1f03e0 | 2a1f03e0 | MOV W0,WZR |
| 40 | f9000048 | 9b01a128 | STR X8,[X2] or MSUB X8,X9,X1,X8 |
| 44 | d65f03c0 | f9000048 | RET or STR X8,[X2] |
| 48 | — | d65f03c0 | RET |

The independently read symbol lengths are 48 and 52 bytes; file offsets are 328 and 376. The signed branch immediate is in instruction units (4 bytes). CBZ at +24 in quotient adds 20; CBNZ at +28 adds 16. In remainder they add 24 and 20 respectively. All four branch edges therefore land on the corresponding RET and no other edge can skip the store or status assignment in the success path.

## Derivation for every signed operand pair

Define `M=2^63`, `a,b ∈ [-M, M-1]`; use the two's-complement 64-bit bit pattern of either argument in its register. Preconditions: X0 and X1 contain those bits; X2 is an aligned, valid, writable 8-byte output location, and X30 is a valid return address. As for any machine leaf, execution assumes normal instruction semantics and excludes external interference; invalid pointers are not source arithmetic cases.

1. MOV constructs exactly the bits for `-M` in X9 and preserves `a` in X8. CMP sets Z iff those bits equal the bits of `a`. MOV W0,#1 does not alter NZCV.
2. CCMN takes the EQ arm iff that Z was 1, adding 1 to X1 and setting NZCV. On the other arm it sets NZCV to the immediate 0, including Z=0. In the EQ arm its Z is 1 iff `b+1 ≡ 0 (mod 2^64)`, exactly `b=-1` in the signed domain. CSET W9,EQ therefore yields exactly 1 iff `a=-M ∧ b=-1`; otherwise it yields 0. Writes to W-registers zero-extend, but no signed argument is lost (a remains X8, b remains X1).
3. CBZ X1 therefore returns status 1 without writing memory precisely when `b=0`. After that guard, CBNZ W9 returns status 1 without writing memory precisely on the singular overflow pair. These are disjoint conditions. The paths are fixed and strictly forward, so none can loop.
4. Every remaining pair has `b≠0`. The mathematical truncated-toward-zero quotient `q=sign(a/b) floor(|a|/|b|)` has magnitude at most `M`. A positive quotient equal to M could arise only when `a=-M, b=-1`; that pair is excluded. Negative quotient -M is representable. Thus q is in the signed 64-bit range and SDIV preserves its exact two's-complement bits.
5. For remainder let `r=a-q*b`. From truncation toward zero, `|r|<|b|≤M` and r has the sign of a or is zero. Hence `r ∈ [-M+1, M-1]`. MSUB computes the low 64 bits of `a-q*b`, which equal the unique two's-complement representation of r even if one reasons about intermediate modular multiplication. The singular overflow case is still intentionally excluded for rem, matching checked IR5, including when the mathematical remainder alone would equal 0.
6. On success W0 is zeroed, exactly one STR writes the resulting 64-bit value to the unmodified X2, and RET returns. On failure neither STR nor success status assignment executes. Apart from volatile X0/X8/X9, NZCV, and the success output, no architecturally visible state is modified by either template under its valid-pointer ABI preconditions.

This is an exhaustive path argument with algebra on all signed input values, not an extrapolation from sampled executions. It is conditional on the independent parser accepting only the stated canonical IR pattern and the entire exact machine template at the validated symbol interval. It is not a claim that the object as a whole is a safe program.

## Validation checklist

Require exact selected-symbol length (48/52) and exact words including both branch immediates, width/condition fields, RET register, STR base/offset, arithmetic operand registers and status instruction. Reject all template mismatch, missing symbols, selected-section relocation and out-of-profile IR. Module-level parsing must not describe a success as a proof of arbitrary other functions. If the IR5 header is admitted only for modules containing div/rem, header-only version forgery must be rejected. Check each positive result against the complete bytes and function signature/operation order, not a substring or hash alone. Modified instruction/data bytes, a changed IR operation, wrong operand order, and malformed conditional paths are reasons to refuse certification, not necessarily proofs of exploitable failure.
