# Sentinel L5 — IR8 i64 leaf, Linux x86-64 ELF v1 (experimental)

Profile ID: `dur3-l5-ir8-i64-leaf-elf-x86_64-v1`.
This is a finite **selected object-function** translation-validation profile,
not verification of the full typed backend, optimizer, linked code, full
program, source semantics, source provenance, Windows ABI or arbitrary ELF.
The checker never executes an input object. A separate native test executes
only the exact pinned fixture authored for this test (not mutated or arbitrary
input bytes). The existing ARM64 Mach-O and legacy profiles are unchanged.

## Admission and ABI assumptions

The shared independent IR8 syntax admission from `sentinel_typed_i64.py`
requires canonical ASCII `DURIR 8 i64-bool-checked`, ordered distinct function
names, canonical spans, explicitly typed i64 results and arguments, 0–2
parameters, at most 64 functions, and selected bodies from the exact list
below. Root `main` must be nullary `const 0; ret`. Every declaration must fit
the narrow syntax, but only the selected machine symbol is certified. Bool
arguments/results, locals, calls, arbitrary control flow, multiplication,
division/remainder, shifts, negative/large constants and other IR operations
are deliberately refused. Equivalent but different machine encodings also
fail closed.

The caller obeys System V AMD64: `RDI`, `RSI` are successive i64 value
arguments; the next integer-register position (`RDI`, `RSI` or `RDX`)
holds a valid ordinary writable, aligned 8-byte output pointer. `EAX` is the
32-bit ABI result: zero on successful store, one on checked arithmetic fault
with no output store. `RSP` points to a valid ordinary return address; stack
and return address are not aliased by the output, output is not code, and
there is no concurrent interference. `RET` pops that caller-provided address.
No claim about memory/address validity, signal handling, asynchronous unwind,
resource/fuel/trace, linking, execution boundary security or whole-program
behavior. System V is not Win64.

## Exact instruction argument

The proof uses complete byte templates, not a byte-string search through
untrusted code. All selected instructions are accounted for. The only
ordinary memory output access is the specified successful eight-byte store;
`RET` performs its mandated valid-stack return-address access.

* Nullary `const k; ret`, k in 0..65535: `48 c7 07 imm32` (`MOVQ imm32,(RDI)`)
  sign-extends the immediate to the exact nonnegative i64 value and stores
  eight bytes; `31 c0` (`XOR EAX,EAX`) sets success zero; `c3` is `RET`.
  Total 10 bytes. The pinned source includes k=0 and k=42.
* `arg 0; ret` with one argument: `48 89 3e` stores unmodified `RDI` into
  `(RSI)`. `arg 1; ret` with two arguments: `48 89 32` stores unmodified
  `RSI` into `(RDX)`. Both finish `31 c0 c3` (zero status and return), 6 bytes.
* Direct `arg 0; arg 1; bitand/bitor/bitxor; ret`: respectively
  `48 21 f7`, `48 09 f7`, `48 31 f7` compute AND/OR/XOR of `RDI` and `RSI`
  into volatile `RDI`, exactly for every signed i64 bit pattern. `48 89 3a`
  stores into `(RDX)`, then `31 c0 c3`. Unary `arg 0; bitnot; ret` uses
  `48 f7 d7` (`NOT RDI`), `48 89 3e` stores into `(RSI)`, then `31 c0 c3`.
  Each 9 bytes; no arithmetic fault path is required.
* Direct `arg 0; arg 1; add/sub; ret`: `48 01 f7` / `48 29 f7` compute
  signed sum/difference low bits in volatile `RDI`, setting OF iff the
  mathematical result is outside i64. Unary `arg 0; neg; ret` uses
  `48 f7 df` (`NEG RDI`) with OF iff the input is i64 minimum.
  The exact `71 06` at offsets 3–4 is `JNO rel8=6`, landing at byte 11
  only if OF=0, skipping all six bytes of the failure block.
  On OF=1, `b8 01 00 00 00 c3` sets EAX=1 and returns immediately without
  output store. On OF=0, `48 89 3a` (binary) or `48 89 3e` (unary)
  writes the exact representable result into the unmodified next argument
  register pointer, `31 c0 c3` sets EAX=0 and returns. Exactly 17 bytes.

These instructions modify only volatile argument/result registers and flags,
and the stated success memory. Callee-preserved registers and stack pointer
are unchanged before RET. Since the relative branches and lengths are exact,
no selected control path can enter inter-function alignment padding or a
neighbor. On success the ABI output bits match the pure i64 IR; on arithmetic
fault, the output is unmodified. Mutations/tests support, but do not replace,
this instruction argument.

## ELF boundary

The profile admits only the exact specified narrow LLVM19 envelope: ELF64
little-endian System V x86-64 `ET_REL`, no program headers, seven specific
sections (`NULL`, shared `.strtab`, executable/nonwritable `.text`, empty
non-executable `.note.GNU-stack`, `.eh_frame`, `.rela.eh_frame`, `.symtab`),
validated section types/flags/size/alignment/ranges and their expected
nonoverlap. The only relocation section has `sh_info` targeting `.eh_frame`,
not `.text`; expected one PC32 section-symbol relocation per function is
bounded to unwind bytes with exact addend referring to corresponding text
entry. This checks metadata shape, not semantics of unwind content or any
relocated/linked image. No text relocation or extra section, symbol or alias.

The complete global symbol inventory is `dur8_` plus exact ordered IR names,
with `STB_GLOBAL STT_FUNC`, default visibility, text index and exact explicit
`st_size`. Entry positions are distinct, aligned to 16, tightly fenced by
nonoverlapping expected spans; the final span ends text. Unlike Mach-O,
ELF `st_size` fences machine function bytes and omits alignment padding.
The profile deliberately does not prove padding bytes or unselected machine
symbols; tests demonstrate that scope (a changed unselected function does
not invalidate a selected proof, but its own proof refuses). It also refuses
cross-architecture objects in both directions. No fallback to old machine
profiles.

## Reproduction and evidence

Reuse Phase32 source `fixtures/typed-i64-leaves.dur` and canonical IR
`fixtures/typed-i64-leaves.durir`. New LLVM19.1.7 object fixture
`fixtures/typed-i64-leaves.elf.b64` decoded SHA256
`03c756b17050c464d678ceabf562216ea010f2115f29b9e8ef606714edb62416`.
Historical actual reference inputs:

* Compiler snapshot SHA256 `14cfc2222b0f55a150bd3f34740130d108ac66aa1053393f875780301c5b6356`
* LLVM19.1.7 llc SHA256 `757877e6d5dd8bd9607a1515284e8ff39c8acb784b5f0ed789187531129cd790`
* Source SHA256 `21f25c49fe557acb71181f39e52332cc6139af4e4916847325b71068ab4bd0cb`
* IR SHA256 `ed3f3e9ee072d992a5dfe5fe40e669f5db7e7364b30cd67234d15292a8a37193`

```sh
"$DUR" typed ir fixtures/typed-i64-leaves.dur > /tmp/typed-leaves-x86.durir
"$DUR" typed llvm fixtures/typed-i64-leaves.dur --target x86_64-linux > /tmp/typed-leaves-x86.ll
"$LLC" -filetype=obj -O2 /tmp/typed-leaves-x86.ll -o /tmp/typed-leaves-x86.o
python3 sentinel_typed_i64_elf.py /tmp/typed-leaves-x86.durir /tmp/typed-leaves-x86.o add \
  --source fixtures/typed-i64-leaves.dur --dur "$DUR"
GENESIS_SENTINEL_DUR="$DUR" GENESIS_SENTINEL_LLC="$LLC" \
  GENESIS_SENTINEL_CC=/usr/bin/cc python3 -m unittest -v test_sentinel_typed_i64_elf
```

The optional `--source` and `--dur` must be supplied together. The checker
snapshots the supplied explicitly trusted local compiler, source, IR and
object, validates bounds, and replays canonical *typed* IR from that compiler.
A byte mismatch returns `SOURCE_IR_MISMATCH`, exit 3. Other refusals exit 2.
Selected `VERIFIED_LEAF` exits 0. This source replay is provenance, not
independent frontend proof. Without both options the proof is IR-to-object only.

Actual evidence: all 11 pinned selected symbols (119 function bytes), all
952 single-bit changes in selected instruction intervals refused, every
19,536 truncated-prefix case refused, wrong architecture, metadata/relocation,
alias/overlap/size controls, and unsupported IR refused. Actual Genesis and
LLVM19 regeneration byte identical. The independent optional native Linux
x86-64 harness links and executes only the exact pinned trusted object checked
above, with 317 status/result/no-store cases including i64 boundaries and
arithmetic overflows (host checked overflow builtins as oracle). This native
fixture test is distinct from the checker and not a proof of arbitrary linked
program execution. All 8 focused tests passed with actual LLVM and native
compiler gates enabled.


### Canonical LLVM19 parity and CIE/FDE metadata

Both even and odd function inventories are admitted when the exact stackless
LLVM19 x86-64 envelope matches. The unwind section comprises a 24-byte
canonical zR CIE, one 20-byte FDE per text symbol, and four zero DW_CFA_nop
bytes included in the final FDE only for an odd inventory. Each FDE length,
back-pointer to the single CIE, zero initial-location field, full instruction
interval size, and zero augmentation/CFI padding must exactly match.
Each location must have exactly one R_X86_64_PC32 relocation at its
canonical FDE offset, referencing the text section symbol with the matching
function start as addend. No relocation can target executable text.
The checked-arithmetic sibling shares this metadata validator, and the
comparison and Bool ABI siblings already share the original ELF validator.
This checks exact canonical metadata consistency, not unwind semantics,
arbitrary ELF, linked images, or whole-program correctness. Variant layouts
not represented by this exact envelope still fail closed.
