# Sentinel L5 — zero/descending u16 conditional results (experimental)

Independent profile for canonical IR8 comparison of two signed i64 inputs,
exact branch `brfalse 6`, and distinct u16 result literals returned as i64.
At least one literal must be zero or the true literal greater than false.
Only six signed/equality predicates, standard trivial main and matching
module leaf inventory. No negative, equal, positive ascending pairs,
locals, calls, arbitrary branch targets or unbounded CFG.
Existing positive ascending profile remains unchanged.

ARM64 exact selected interval starts CMP X0,X1. Cases:

* Descending positive nonadjacent: MOVZ W8,false then W9,true. CSEL X8,X9,X8
  using original predicate; MOV W0,WZR; STR X8,[X2]; RET.
* Descending positive adjacent: MOVZ W8,false; MOV W0,WZR; CSINC X8,X8,X8
  with inverse predicate (select smaller false value or increment once);
  STR X8,[X2]; RET.
* Zero/nonzero and nonzero not a power of two: MOVZ W8,nonzero; MOV W0,WZR;
  exact CSEL X8,XZR,X8 or X8,X8,XZR for original predicate; store and RET.
* Zero/nonzero power of two: MOV W0,WZR; exact CSET W8,desired predicate
  (CSINC W8,WZR,WZR,inverse desired). If nonzero=1, store and RET immediately.
  Else UBFIZ X8,X8,#k,#32 (UBFM immr=64-k, imms=31; k=1..15).
  Input W8 is precisely 0 or 1, so left shift yields exactly 0 or 2^k.
  Store and RET. No arbitrary bitfield operation is admitted.

SysV x86-64 CMP RDI,RSI followed by inverse Jcc rel8=10, false target exact
byte 15; each complete arm MOV [RDX],imm32 (zero-extended result by
sign-extension of a nonnegative u16), XOR EAX,EAX and RET. Both paths
store exactly once and return zero status.

Exact selected machine words/bytes, declared inventory, size and strict
shared object metadata/relocation envelopes required. No text relocation.
Other machine layouts fail closed, even if equivalent. ABI assumptions:
valid platform return stack or address; aligned writable 8-byte output
disjoint from code and live stack. No claim for linked code, unwind
semantics, other symbols, alignment gaps, source correctness, arbitrary
memory safety, fuel/trace, native ARM execution or whole-program proof.

Direct standalone (object treated as data only):

    python3 tools/genesis/sentinel/sentinel_typed_zero_descending_select.py input.durir output.o lt --target x86_64-linux

Integrated report profiles:
`x86-i64-zero-descending-select` and `arm64-i64-zero-descending-select`.
Report VERIFIED remains scoped, certified=false and certificate=null.

Actual LLVM19 fixture covers 13 functions, all predicates, CSET, UBFIZ
shifts 1,2,4,7,15, descending adjacent/nonadjacent, nonpower literal
selection in both arm orientations. 5,096 selected machine-bit mutations
refused; every truncated object prefix, cross-arch, malformed IR refused.
Independent signed flags and literal interpretation over 1,053 input
pairs per architecture, actual Linux x64 and original VM compared to
same 1,053 independent integer results. Trusted fixture only is executed
on native host. ARM interpretation is not native execution or emulation.
