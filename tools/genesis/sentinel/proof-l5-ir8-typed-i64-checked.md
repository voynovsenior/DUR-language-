# Sentinel L5 — IR8 i64 direct checked arithmetic (experimental)

Independent profiles, selected function only:

* `dur3-l5-ir8-i64-checked-direct-macho-arm64-v1` — baseline ARM64 macOS Mach-O.
* `dur3-l5-ir8-i64-checked-direct-elf-x86_64-v1` — Linux x86-64 System V ELF.

These separate profiles admit only exact canonical typed IR8 all-i64 direct
`arg 0; arg 1; mul/div/rem/shl/shr; ret` leaves and nullary zero `main`.
Every declared function must match this narrow signature/body language (at
most 16 declarations; ordered distinct names, canonical spans, two explicit
i64 args for checked ops), but **only the selected machine function** is
proved. No generic backend/optimizer/linked image/source semantics/Bool ABI,
Windows ABI, arbitrary ELF/Mach-O, locals, calls, general expression trees,
resource/fuel/trace or whole-program certification. Prior machine profiles,
fixtures and rejection behavior are unchanged. The checker never executes
an input object. Native tests execute only the newly authored exact pinned
trusted ELF fixture, never user-supplied code/mutations; ARM64 case is
cross-compiled object validation, not physical macOS execution.

## ABI assumptions

The caller obeys AAPCS64 or System V AMD64 respectively: signed i64
arguments in X0/X1 (ARM64) or RDI/RSI (x86), output pointer in X2/RDX, and
status i32 in W0/EAX. A nullary zero-main receives output pointer in X0/RDI.
The output points to valid ordinary writable aligned 8-byte storage,
nonaliased with executing code, return address/stack, or concurrent
interference. A valid return address is supplied in X30 (ARM64) or valid
caller return stack (x86). Return 0 means one exact output write; return 1
means arithmetic fault with no output store. The checked operations' logical
fault reasons may differ but the ABI exposes only status. No proof of pointer
validity, asynchronous unwind, linker behavior or execution environment.
Only volatile registers/flags change, plus the designated successful output;
callee-preserved registers and SP/RSP are untouched before RET. x86 RET
accesses the assumed valid caller return address.

## Exact instruction argument, ARM64

For each operation the checker matches the **entire** selected symbol bytes
(including precise branch displacements, no arbitrary suffix). The baseline
LLVM19 patterns are the typed `dur8_*` counterparts of earlier narrow
legacy ARM64 checked arithmetic paths, admitted here by separate typed IR
syntax and exact typed symbol namespace, not by accepting previous profiles.

* `mul`: `MUL X8,X0,X1` and `SMULH X9,X0,X1` compute the low/high halves of
  the exact signed 128-bit product. `CMP X9,X8,ASR #63` is equality iff the
  high half equals sign extension of the low half, precisely i64
  representability. `B.EQ` at byte 12 targets byte 24; unequal path sets
  W0=1 then returns, no store. Equal path sets W0=0, stores X8 at X2 and
  returns. 36 bytes.
* `div/rem`: preserve dividend in X8 and materialize MIN in X9. `CMP X0,X9`
  establishes Z iff dividend MIN; `CCMN X1,#1,#0,EQ` yields Z iff dividend
  MIN AND divisor -1 (otherwise NZCV=0000), `CSET W9,EQ` records overflow.
  W0=1 remains set. `CBZ X1` and `CBNZ W9` both branch exactly to final RET
  for zero divisor or MIN/-1, before any store or division. Successful
  `SDIV` rounds toward zero. For quotient, result X8 is stored. For remainder,
  `SDIV X9` provides q then `MSUB X8,X9,X1,X8` computes `a-q*b` modulo
  2^64; actual remainder magnitude < |b| and sign of a (or zero), hence
  representable; modular bits are exact even if intermediate product is
  considered modulo 2^64. W0=0 and one output store on success. Complete
  quotient 48 bytes, remainder 52 bytes, including final RET.
* `shl`: `CMP X1,#63; B.HI` is an unsigned bound, rejecting all negative i64
  counts (large unsigned) and >63 before any masked shift. `LSL X8,X0,X1`
  computes low 64 bits, `ASR X9,X8,X1` sign-extends the shifted value back;
  equality to original X0 holds exactly when mathematical `a*2^count` fits
  signed i64. `CMP`/`B.EQ` branches to success; mismatch or invalid count
  goes to W0=1/RET without output. Success W0=0/store X8/RET. 44 bytes.
* `shr`: `CMP X1,#64`/`B.LO` accepts exactly unsigned 0..63, otherwise
  W0=1/RET without store. On success preserve input X8, set W0=0, `ASR X8`
  arithmetic sign extension then store/RET. 36 bytes.
* Main: preserve output pointer X8, status zero, store XZR, RET. 16 bytes.

For shift-left representability argument: with count c (0..63) and low
64-bit result y, signed arithmetic y>>c sign-extends the surviving high
bits; `(y>>c)==a` iff discarded top c bits were all equal to the surviving
sign bit. That is exactly signed a in `[-2^(63-c),2^(63-c)-1]`, including
c=0 and c=63. No dynamic hardware shift masking is admitted before count
guard. Signed right shift is floor division by 2^c, not truncation toward
zero for negative nonmultiples.

## Exact instruction argument, x86-64 System V

* `mul`: `IMULQ RSI,RDI` sets OF (and CF) iff the exact signed product
  cannot be represented in signed 64 bits. `JNO rel8=6` at byte 4 targets
  byte 12, skipping `MOV EAX,1; RET` failure. On success store RDI into
  `(RDX)`, XOR EAX,EAX, RET. 18 bytes.
* `div/rem`: `MOV RDX,RCX` preserves output. `MOVABS MIN,RAX; XOR RDI,RAX`
  computes `a xor MIN`; `MOV RSI,RDX; NOT RDX; OR RAX,RDX` gives zero iff
  both `a==MIN` and `b==-1`. `SETE AL` records this Boolean. `TEST RSI,RSI`
  then short JE, and `TEST AL,AL` then short JNE, both target exact failure
  block at byte 51 (EAX=1; RET). Thus no division-by-zero or signed quotient
  overflow reaches hardware IDIV (including remainder, where MIN/-1 is a
  fault in the IR). On success `MOV RDI,RAX; CQTO` sign extends dividend
  into RDX:RAX; `IDIVQ RSI` gives quotient truncated toward zero in RAX,
  exact signed remainder in RDX. Store RAX (div) or RDX (rem) to preserved
  `(RCX)`, EAX=0, RET. Each 57 bytes. All guards precede CQTO/IDIV.
* `shl`: `CMP RSI,63; JA` unsigned count guard goes exactly to failure at
  byte 26, rejecting all negative/out-of-range counts before shifts.
  `MOV RSI,RCX; MOV RDI,RAX; SHL CL,RAX; MOV RAX,RSI; SAR CL,RSI` implements
  low result and sign-extension round-trip, `CMP RDI,RSI; JE` at byte 24
  targets byte 32 iff representable, by the same range argument above.
  Failure EAX=1/RET before store. Success store RAX to `(RDX)`, EAX=0, RET.
  38 bytes.
* `shr`: `CMP RSI,63; JBE` accepts exactly 0..63 and targets byte 12,
  otherwise failure EAX=1/RET. Move ESI to ECX (the admitted count is tiny),
  `SAR CL,RDI` sign-extends, store RDI/(RDX), EAX=0, RET. 23 bytes.
* Main: `MOVQ imm32=0,(RDI); XOR EAX,EAX; RET`, 10 bytes.

All of these branch displacements, register encodings, memory forms and
return instructions are matched byte-for-byte; no unrecognized alternative
machine sequence is admitted. No selected path jumps into neighboring
symbols or alignment padding. The mathematical arguments rely on stated
architectural instruction semantics, not sample-based simulation alone.

## Object boundary

ARM64 reuses only the earlier strict typed Mach-O envelope parser, not its
leaf proof admission. It requires the exact thin baseline relocatable shape,
validated command/table ranges and pure text without text relocations, exact
external `_dur8_` name inventory, unique aligned symbol starts, next entry or
text end as fence. Unwind section bytes and relocations are separated but not
semantically certified. ELF has separate narrow layout admission for the
longer direct checked templates and naturally even/odd LLVM19 unwind size
`align(24+20*count,8)`; the former leaf profile's exact fixture shape remains
unchanged. ELF64 little-endian baseline System V ET_REL, exactly seven
sections and no executable program headers; text executable nonwritable,
exact section types/flags/ranges, only bounded unwind relocations targeting
`.eh_frame` (not `.text`), exact `dur8_` global STT_FUNC inventory, explicit
symbol sizes matching expected templates, aligned nonoverlapping entries,
no aliases. ELF alignment padding between function intervals is excluded
from proof, as are other machine function bodies. Proof does not interpret
unwind behavior or linked relocations. Cross-architecture objects rejected.

## Reproduction and concrete evidence

Fixtures: `fixtures/typed-i64-checked.dur`, exact canonical IR8
`fixtures/typed-i64-checked.durir`, actual LLVM19.1.7 `typed-i64-checked.macho.b64`
and `typed-i64-checked.elf.b64`. Historical fixture-generation checksums:

* Source: `69ff904d995c89bec6e3dfc516272a66653f76690d4ecbdd265f0f31b64c88cb`
* IR: `b51c2443b3ac3f8ecee1306b58359b957ee4f51faf42c665681513f17c1e7b2c`
* Trusted compiler snapshot: `3a0e69937222d75bff6686f0dd9c2c28dab47e5a8d28a2b0b81529ec1e3bb2dd`
* LLVM19.1.7 llc: `757877e6d5dd8bd9607a1515284e8ff39c8acb784b5f0ed789187531129cd790`
* Decoded Mach-O: `ae22a20c7a3ffe045b11b88a7d6031b1f71974a6da66196744ff67f523ca21d4`
* Decoded ELF: `b35f1d4ac98b13e5b5100ac56de51b09512a60896f891701b2b1f75112f78fd1`

```sh
"$DUR" typed ir fixtures/typed-i64-checked.dur > /tmp/typed-checked.durir
for target in arm64-macos x86_64-linux; do
  "$DUR" typed llvm fixtures/typed-i64-checked.dur --target "$target" > "/tmp/checked-$target.ll"
  "$LLC" -filetype=obj -O2 "/tmp/checked-$target.ll" -o "/tmp/checked-$target.o"
  python3 sentinel_typed_i64_checked.py /tmp/typed-checked.durir "/tmp/checked-$target.o" product \
    --target "$target" --source fixtures/typed-i64-checked.dur --dur "$DUR"
done
GENESIS_SENTINEL_DUR="$DUR" GENESIS_SENTINEL_LLC="$LLC" \
  GENESIS_SENTINEL_CC=/usr/bin/cc python3 -m unittest -v test_sentinel_typed_i64_checked
```

`--target` is mandatory; the optional `--source` and `--dur` must appear
together, explicitly trusted compiler only. Source replay compares exact
canonical typed IR bytes and snapshots sources/objects/compiler hashes;
not independent frontend semantics. Exit 0 for `VERIFIED_LEAF`, 3 for
`SOURCE_IR_MISMATCH`, otherwise 2. No fallback to old machine profiles.

Concrete tests: two actual compiler+LLVM19 regenerated object binaries
byte-identical; 12 selected symbol intervals (232 ARM bytes, 203 ELF bytes),
all 3,480 single-bit changes in selected machine intervals rejected,
15,072 truncated-prefix cases rejected, unsupported IR/architecture, metadata,
relocation, alias controls. Actual native Linux x86-64 C harness linked and
executed only the exact pinned trusted ELF fixture: 981 result/status/no-store
cases (`14×14×5+1`), min/max/sign/zero/count boundaries, wide integer oracle
for multiplication and shifts, and adjacent output canaries. All 8 focused
tests passed with real compiler/LLVM/native gates enabled. The native harness
is separate verification evidence, not the proof of arbitrary machine code.
