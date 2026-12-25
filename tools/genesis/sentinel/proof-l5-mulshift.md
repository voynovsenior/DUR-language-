# Checked signed multiply and shifts (Phase75)

Separate selected-object L5 profiles arm64-i64-checked-mulshift
(ARM64 Mach-O) and x86-i64-checked-mulshift (Linux x64 ELF) qualify
the exact four pure three-input IR8 signed i64 shapes:
(a*b)<<c, (a*b)>>c, (a<<b)*c, (a>>b)*c.

Exact complete selected function bytes and ordered symbol inventory,
object bounds, sections, relocations and canonical metadata checks are
mandatory. Independent decoding checks actual ARM MUL and SMULH operand
fields, and CMP Xhigh,Xlow,ASR #63. High and low halves must refer to the
same exact symbolic operand pair; the high/sign compare must use those
same halves. On x64 the two-operand 64-bit IMUL's register operand fields
and signed overflow condition JO/JNO are decoded. Any uninitialized or
wrong provenance is refused. ARM high-half comparison uses equality
polarity; count comparison uses unsigned HI/LO thresholds; x64 count
comparison uses unsigned JA/JBE. The shift's full-width count guard must
precede masked machine shifts; checked left shift additionally shifts back
the exact same result by the same count and compares against original input.

The ordered symbolic path proof checks each operation's full expression,
first fault, result register, and output pointer provenance. The two
operations are fault-capable, so neither may be speculatively elided or
performed after an earlier failure. Invalid count or overflow returns
status1 without store, successful result is stored once to original output
pointer and returns status0. There are four paths for each left-shift
composition and three for right-shift composition. Native status1 does not
encode separate fault categories. Valid platform stack/return and writable
aligned 8-byte output disjoint from code and live stack are assumptions.

66 pinned Z3 UNSAT queries: 64 fixed valid-count widened 128-bit left,
reverse-overflow and signed right-shift lemmas; one full 64-bit count guard
lemma including negative and >63 values, preservation under low32/low6
count masking; one 128-bit abstract product projection/representability
lemma applicable to any product bit vector. The last proves high half
versus sign replication of low equals whole-wide sign extension test.
ISA signed full product semantics and same exact operand decoding are
explicit premises: this is not bit-blasted nonlinear equivalence of
arbitrary multiplier implementations. A signed i64*i64 mathematical
product fits signed i128 (magnitudes <=2^63, product <=2^126).
The ordered exact expression substitution composes these lemmas.

Actual LLVM19.1.7 object SHA-256:
* ARM64 Mach-O 582a87d034b646f9e205dd7f4f43ab3301b7fb29a675dbe1cd78b4bf4253073c
* x64 ELF a8cb6c8636fb1096b09735f90e393b1663306dbb0a3919d058b20ccc4c4fd12d

Tests regenerate exact actual objects and canonical IR; reject 2984
single-bit selected instruction mutations and all object truncations,
cross-target/IR/profile changes. Independent decoder tests bypass the
template verifier and reject wrong count/reverse and multiply overflow
branch polarity, high-half source, low/high compare shift and ABI
output-pointer provenance. 1152 actual Linux x64 and exact original VM
cases compare independent signed math, separately checking original VM's
fault category and PC and preserved native canary. Critical cases include
earlier multiply overflow with invalid later shift count, left-shift
overflow before zero multiplication, and multiply overflow after valid
right shift. No source/frontend proof, linked code, unwind semantics,
native ARM execution, VM fuel/trace, other functions, whole-program
proof or certificate. Previously admitted profiles are unchanged.
