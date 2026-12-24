# Sentinel: bounded machine checks

Run from the repository root:

```sh
python3 tools/genesis/sentinel/sentinel.py program.durir program.o identity --source program.dur
python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
```

This prototype does not disassemble arbitrary executables, execute the object, or call the compiler. `VERIFIED_LEAF` means: **for every argument bit pattern**, at entry to the selected function with the documented ABI, the inspected ARM64 instructions implement the selected operation under the checked-i64 ABI. Successful arithmetic writes the result and returns 0; overflow (and for direct IR5 division/remainder, zero divisors) returns 1 without writing the output. For copy/constant, the checker uses symbolic argument identities and 64-bit constants, not example input values. For checked arithmetic, it recognizes only the prescribed complete seven-, nine-, twelve- or thirteen-instruction templates and validates every path.

**Assumptions:** baseline little-endian ARM64; a valid ordinary call (including return register); the final argument is a valid, aligned, writable, non-code i64 pointer. At most seven signed i64 inputs, no stack arguments. It inspects only a regular pure-instruction section without relocations of a thin ARM64 Mach-O object and a single ordinary external definition. The build toolchain, caller, loader, later linking, and deployment are outside scope. A malformed container is not certified as loadable. No statement about other functions, metadata, or unexecuted trailing bytes. Symbols are accepted only from the object table, not by guessing a byte pattern.

**Why a passing copy/constant check is meaningful:** at entry each known register denotes exactly an input or the output pointer. The supported register copies and immediate operations preserve these symbolic meanings. The only memory operation permitted is a single 8-byte write to the unmodified output address. Returning requires this value to equal the requested IR result and the low 32 bits of x0 to equal zero. Callee-preserved registers, SP, flags, and LR cannot be modified by the accepted trace. The proof is conditional on this hand-written decoder and the ARM instruction/ABI model; it is not a mechanized proof of the checker itself.

**Why a passing ADD/SUB check is meaningful:** the IR must be exactly `arg 0; arg 1; add` or `arg 0; arg 1; sub`, with exactly two arguments. The seven machine words must encode ADDS/SUBS X8,X0,X1; B.VC to byte 16; MOV W0,#1; RET X30; MOV W0,WZR; STR X8,[X2]; RET X30. ADDS/SUBS writes the low 64 result bits and sets V exactly when the mathematical signed result cannot be represented in 64 bits. Hence on V=1 execution returns 1 with no store, and on V=0 the branch takes execution to the unique success block, which returns 0 after storing the result to the original output pointer. These two paths exhaust the input space regardless of starting flags; no hidden memory accesses, SP or callee-preserved register modifications are admitted. NZCV is caller-clobbered under the ordinary ARM64 ABI. This is a finite template check using the documented architectural semantics, not an instruction search or an empirical arithmetic test. Alternative semantically equivalent encodings may be rejected.

**NEG:** an exact one-argument `arg 0; neg` leaf is checked against the same seven-instruction structure with NEGS X8,X0 (SUBS X8,XZR,X0) at entry and STR X8,[X1] at success. Signed subtraction from zero sets V exactly when the argument is -2^63, the only unrepresentable negation. The same two-path proof applies, with X1 preserved as the output pointer.

**MUL:** an exact two-argument `arg 0; arg 1; mul` leaf must encode MUL X8,X0,X1; SMULH X9,X0,X1; CMP X9,X8,ASR #63; B.EQ to byte 24; MOV W0,#1; RET X30; MOV W0,WZR; STR X8,[X2]; RET X30. For any two signed i64 inputs, their exact product fits in signed 128 bits. MUL/SMULH yield respectively the low modulo-2^64 half and signed high half of that product. CMP sets Z if and only if the high half equals the sign extension of the low half (either all zero or all one), which is equivalent to representability as signed i64. Thus B.EQ reaches success exactly for representable products, storing the low half through unchanged X2; overflow returns 1 without a store. These exhaust all inputs, with only caller-clobbered X0/X8/X9/NZCV and the output modified, SP and LR unchanged. This check is exact, not a proof of arbitrary machine-code multiplication strategies.

**Limits:** supports DURIR 1: one `arg` or `const` leaf or a direct checked ADD/SUB/NEG/MUL in exactly the accepted template with the prescribed operands. Only the additional IR3, IR5 and IR6 leaves documented below are supported. All other arithmetic, branches, calls, loads, unfamiliar instructions, and DURIR 2/4 or other IR3/5/6 expressions are `UNVERIFIED`, not “compiler error” or “unsafe”. The only return allowed is RET X30; at most 32 instructions are interpreted. No M5 execution is implied. Other architectures/object formats fail closed. No `--certified` flag.

JSON includes the full object and IR SHA-256, function, profile, byte range (or offending instruction offset when known), and the IR-supplied source span. Optional source SHA-256 identifies the supplied bytes, **not** a proof of source-to-IR correspondence; use the compiler's canonical lowering for that pair. The diagnostic of a mismatching stored value points at the store, not necessarily its producing instruction. Script status is 0 for the bounded success, 2 for an unsupported or unproven pair.

Tests include a real LLVM 19.1 cross-compiled object (`fixtures/llvm19-macos-arm64.o.b64`, reference LLVM IR alongside), machine word mutations, relocation rejection, and truncated object cases. Example fixture IR (other symbols need not be checked):

```
DURIR 1 i64-checked
fn answer 10 12
const 42
end
fn identity 22 23 x
arg 0
end
fn main 30 31
const 0
end
```

The separate pinned `fixtures/profile.dur` / `.durir` / `.macho.b64` set was generated end to end using the Genesis compiler, followed by LLVM 19.1.7 `opt -passes=verify -disable-output` and `llc -O2 -filetype=obj` targeting arm64-macos. It contains two verified leaves and one unsupported function (`cube`). To regenerate, run `dur-genesis ir fixtures/profile.dur` and `dur-genesis llvm fixtures/profile.dur --target arm64-macos`, saving stdout as IR and LLVM IR, then assemble with the commands above. Different LLVM versions may emit different instruction sequences.

Input boundary: supply a module admitted by the Genesis frontend. Sentinel performs separate structural, operand, stack, bounds and symbol checks to interpret the leaf, not a second full source-language front end (e.g. it does not duplicate the language's builtin/reserved-name registry). A success is not a certificate that the entire module is legal DUR.

Resource bounds: the CLI opens regular files only and reads at most its configured limit plus one byte (IR 256 KiB, object 16 MiB, source 64 KiB); further caps limit load commands (1,024), sections (256), symbol entries (32,768), and individual symbol names (1,024 bytes). Unsupported sizes and I/O errors return structured UNVERIFIED, without hashes for inputs that were not fully accepted/read. The in-memory check also enforces byte-size limits before hashing. These are engineering limits, not a security guarantee for arbitrary malicious input.

Pinned `fixtures/checked32.dur` / `.durir` / `.macho.b64` contain the actual prior DURIR 1 Genesis compiler output compiled with LLVM 19.1.7 for arm64-macos. Object SHA-256 `a99ca622f43d16bafd067265d76a0ad5a17715d31b7944befe9d318dafb733d4`. Both selected arithmetic functions have 28-byte verified templates. Tests flip every single bit of each selected seven-word body (448 rejected mutations across both bodies), test every truncated template, and reject changed IR operation, reversed operands, and IR2. These mutation tests validate the checker behavior; the proof argument for the accepted template comes from architectural semantics, not the test count.


Phase 3 additionally pins `fixtures/checked-neg-mul.dur` / `.durir` / `.macho.b64` from the actual original DURIR 1 compiler and LLVM 19.1.7 optimized arm64-macos object build, SHA-256 `2384d6040d11d405d8f5d6cf4c328bc96e4ac6ffcc4a323cc3b2219097706000`. Verified paths are 28 bytes (negation) and 36 bytes (multiplication); all 512 single-bit mutations across these bodies are rejected, with every truncated prefix, wrong expression, and IR3 also rejected. This is cross-generated object code, not native M5 execution.

## Source replay (Phase 4)

```sh
python3 tools/genesis/sentinel/verify_source.py --dur /absolute/path/to/dur-genesis \
  source.dur module.durir module.o negate
```

This optional front-end wrapper reads bounded snapshots of the source, supplied canonical IR, object and explicitly chosen **trusted, locally runnable** compiler (max 128 MiB). It executes a temporary, byte-identical compiler copy with fixed argv `ir input.dur` and the snapshotted source in a private temporary directory; no shell, no inherited environment or stdin, no supplied files overwritten. The deadline is ten seconds and stdout is capped at the IR size limit. If compiler output differs byte-for-byte, including source spans, the result is SOURCE_IR_MISMATCH (exit 3). Failed invocation, oversized inputs/output, unsupported machine profile or other errors produce UNVERIFIED (exit 2). A success requires matching replay plus the existing narrow machine check (exit 0). IR2 source may replay successfully but machine verification remains unsupported; IR3 source replay can verify only the narrow Phase 6 conditional templates described below. Reports include hashes of successfully read inputs, compiler bytes and reproduced IR where available, and distinguish source-IR match from machine proof. This binds the provenance of the IR to specific source and compiler bytes; it does not independently prove source-frontend correctness, hash dynamic runtime dependencies, certify arbitrary executable code, or sandbox an untrusted compiler. The selected compiler must work from a copied executable with standard system dependencies.

To exercise the genuine source replay test in addition to the synthetic process/cap tests:

```sh
GENESIS_SENTINEL_DUR=/absolute/path/to/dur-genesis python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
```

## All declared leaves (Phase 5)

```sh
python3 tools/genesis/sentinel/verify_module.py --dur /absolute/path/to/dur-genesis \
  source.dur module.durir module.o
```

Source replay executes once against the same immutable snapshots. On equality, the wrapper enumerates at most 128 admitted DURIR 1 function entries, verifies each against the same object with the existing checker, and reports total, verified, unverified, plus per-function proof kind or failure reason. `ALL_LEAVES_VERIFIED` (exit 0) requires all these declared entries to meet the existing bounded proof profile; a single unproved entry returns UNVERIFIED (exit 2). A source/IR mismatch exits 3 before machine checking. The all-leaves aggregate remains IR1-only: IR2 and later report UNVERIFIED with counts zero (not enumerated), even after successful source replay. A nonzero exit is not necessarily a compilation or safety error.

The aggregate result is **not** a general module/executable certificate and is not a `--certified` build mode. Additional object symbols, relocation/linking outside the inspected functions, runtime, caller, and correctness of the source frontend remain outside scope. The pinned `all-leaves` source/IR/object fixture contains all six proof forms (copy, constant, checked ADD/SUB/NEG/MUL), generated with the prior Genesis DURIR 1 compiler and LLVM 19.1.7 optimized arm64-macos build. Object SHA-256 `bb89a1aa8a0ace7d58ecc23b4a1e54e7ceec1eb8fcad4f5b0d74b9db44a18bd6`. The real mixed fixture demonstrates 2/3 proofs and a negative aggregate; a one-bit machine mutation demonstrates 5/6. A true compiler replay test also checks changed source and the all-leaf positive fixture.


## Direct comparison leaves (Phase 6)

The single-function checker supports precisely four additional IR3 conditional shapes, all with two direct i64 arguments:

| Condition | True return | False return | Machine template |
| --- | --- | --- | --- |
| a < b | a | b | CMP X0,X1; CSEL X8,X0,X1,LT |
| a > b | a | b | CMP X0,X1; CSEL X8,X0,X1,GT |
| a < b | 1 | 0 | CMP X0,X1; CSET W8,LT |
| a == b | 1 | 0 | CMP X0,X1; CSET W8,EQ |

Each exact emitted sequence also sets W0 to zero (without changing flags), stores X8 at the original output pointer X2, and RET X30. In the CSET sequences the status move precedes CSET; it is after CSEL in the operand-selection sequences. Instructions and ordering are checked exactly, including return, store target and operand registers. CMP is 64-bit SUBS to XZR: Z iff equal, N != V iff signed less, Z==0 and N==V iff signed greater; these relations are valid even if the subtraction wraps. Thus CSEL chooses the specified full i64 operand for all bit patterns, and CSET writes exactly 0 or 1 to W8 (architectural zero extension to X8). Both arms are total, so evaluating only the comparison and selection cannot introduce a missing trap. The template writes no other memory and modifies only caller-clobbered X0/X8/NZCV. The proof is conditional on the existing ARM64 and ABI assumptions.

IR3 wire admission is deliberately very narrow: exact argument order, exact branch-false target 6, ret on each direct arm; other declarations must also be exact supported conditionals or plain single-op leaves. Plain IR3 leaves can coexist but are not individually verified under this profile. Arbitrary IR3 control flow, statements, calls, comparisons and operand shapes are not supported. The all-module wrapper remains IR1-only. The fixture `select.dur` / `.durir` / `.macho.b64` was produced with Phase5 DUR Genesis and LLVM 19.1.7 optimized arm64-macos, SHA-256 `94d7d6f8334162951886a27feec417857309ceaa172dc381648bae2ca1488f48`. Four 20-byte machine templates passed, all 640 individual bit mutations and all truncated prefixes rejected. Tested by cross-generation and verification on Linux, not native execution on M5.

## Direct division/remainder leaves (Phase 7)

Leaf machine profile `dur3-leaf-checked-macho-arm64-v5` additionally accepts
**only** these exact IR5 selected function bodies, with exactly two signed
i64 parameters:

- `arg 0; arg 1; div`
- `arg 0; arg 1; rem`

Every other declaration in an admitted IR5 module must itself have a direct
two-argument add/sub/mul/div/rem, direct one-argument negation, or single
argument/constant leaf (at most seven arguments for a plain leaf). This is
structural admission only, not a proof of the other declarations. IR5 additionally rejects the pinned preview lexer reserved spellings, protected
Option/Result, builtin names (conservatively including parameters), and the
main parameter name. This is an independent restricted wire grammar, not a
full source frontend; identifier text does not change arithmetic slot
semantics. Source correspondence still requires the separate replay wrapper.
The IR5 header must contain at least one div/rem operation; arbitrary division
expressions, prefixes, calls, nested branches and other operations are
unverified. A plain or other arithmetic declaration cannot itself receive a
proof under IR5. The all-module verifier remains **IR1-only**.

The checker compares the complete symbol interval with an exact twelve-word
(div) or thirteen-word (rem) template, including both branch displacements,
all operand and destination registers, success and error status, store and
RET. Extra instructions, truncated intervals, and alternative templates are
rejected. For both functions the emitted prefix is:

```text
MOV   X9,#INT64_MIN
MOV   X8,X0
CMP   X0,X9
MOV   W0,#1
CCMN  X1,#1,#0,EQ
CSET  W9,EQ
CBZ   X1,return
CBNZ  W9,return
```

CMP sets Z iff the dividend is INT64_MIN. MOV does not change flags.
Conditional CMN adds one to the divisor when EQ holds, otherwise loads
NZCV=0000; therefore Z is true exactly when the dividend is INT64_MIN and
the divisor is -1. CSET stores that overflow predicate in W9. CBZ and CBNZ
branch to the same final RET (offset 44 for div, 48 for rem). On either
invalid-input path W0 already equals 1, and no store is executed.

Otherwise SDIV computes the signed quotient truncated toward zero, which
fits i64 because both invalid-input cases were excluded. For div it is
written to X8. For rem, SDIV writes X9 and MSUB X8,X9,X1,X8 computes
`a - q*b` modulo 2^64. The mathematical remainder has magnitude strictly
less than that of the nonzero divisor and has dividend sign or is zero,
so it is representable as i64; the modular result has precisely its
two's-complement bits. Both success paths return W0=0 after one STR X8
through unchanged X2. The only modified registers are caller-clobbered
X0/X8/X9 and NZCV; the output address, stack pointer, return address and
callee-preserved registers are unchanged. The proof concerns the native
**generic nonzero error status**, not the VM's separate trap kinds or fuel
accounting. It assumes the same valid ABI, memory and architecture model
as prior templates, and is not a mechanized proof of the checker itself.

Pinned `fixtures/divrem.dur` / `.durir` / `.macho.b64` use the actual
Genesis IR5 compiler and LLVM 19.1.7 optimized arm64-macos object build.
Object SHA-256:
`454f5bfbe34553217e1cb5daf529169a1fe6ab9fba09ec9528854717a66edf3f`.
Proof kinds are `checked-div` (48 bytes) and `checked-rem` (52 bytes).
Cross-generation on Linux is not native execution on M5, a general IR5
machine proof or certification of linked programs.

## IR6 direct bitwise leaves (independent bounded profile)

Leaf report profile `dur3-leaf-checked-macho-arm64-v6` applies only when the
canonical header is `DURIR 6 i64-checked`. IR1–5 report profile and proof
admission remain unchanged. The IR6 parser admits a sorted module with a
zero-argument main and only direct bitwise or plain arg/const leaves (plain
leaves are structural admission, not additional certified IR6 functions).
The selected body must have exactly two i64 arguments and one of
`arg 0; arg 1; bitand/bitor/bitxor`, or exactly one argument and
`arg 0; bitnot`. Other IR6 constructs, including nested expressions, mixed
checked arithmetic, calls, alternative input order and module-level proof,
are refused. This preserves the all-module verifier's IR1-only boundary.

The verifier checks the entire 16-byte symbol interval, with no trailing
instructions admitted. Its finite-path argument is detailed in
[proof-bitwise.md](proof-bitwise.md). No runtime trap is possible for these
four total operators on a valid ABI invocation; the status is always 0 and
the exactly one output store is through the original last argument. No
compiler optimization correctness or general IR6 proof is inferred.

## IR6 bounded bitwise composition (independent truth-table profile)

A second, separate leaf result profile
`dur3-leaf-bitwise-truthtable-macho-arm64-v1` admits a selected pure bitwise
function with **1–3** argument variables and **2–8** bitwise operations.
The exact-template IR6 direct-leaf verifier above remains first and its
successful proof profile and admission are unchanged. Only the new
composition path uses truth tables. The surrounding module is still limited
to plain leaves and narrow bitwise trees (up to 8 operations, no constants
inside composition, calls, locals, branches or arithmetic); a plain
declaration is admitted structurally, not proved automatically.

Each bit position is independent because the admitted operations do not
shift or mix positions. For at most three inputs, there are at most eight
Boolean assignments. The IR parser computes the expected table, and a
separate machine interpreter computes the stored table. This proves equality
for every 64-bit argument bit pattern under the stated ABI assumptions,
not merely for eight sample integers. The verifier accepts unshifted
64-bit AND/ORR/EOR and BIC/ORN/EON only, plus the exact MOV W0,WZR,
one 64-bit output store at zero offset, and the final exact RET X30.
Instructions are limited to 32 and writes to volatile X0–X15 excluding
the output-pointer register. No flags, loads, extra stores, unconditional
or conditional branches, unknown operands or trailing bytes. Equivalent
optimizations may be accepted; unfamiliar encodings are rejected.

See [proof-bitwise-compose.md](proof-bitwise-compose.md) for precise
assumptions, independent table argument, limitations and mutation evidence.
Whole-module verification remains IR1-only; no general IR6 or x86 proof.

## IR7 — direct checked signed shift leaves (ARM64)

The separate profile `dur3-leaf-checked-shift-macho-arm64-v1` recognizes only
canonical direct two-i64-argument leaves `arg 0; arg 1; shl` or `shr`;
other declarations in the same module must be direct shifts or plain leaves
(single argument or constant). Only the requested shift symbol is certified.
The selected complete Mach-O symbol interval must match one of two exact
instruction templates (44 or 36 bytes) from the pinned LLVM 19 fixture.
No machine instruction from the object is executed by Sentinel.

The proof is conditional on the checked scalar ABI's valid writable output
pointer and normal machine semantics. Both templates reject counts outside
signed 0..63; left also rejects mathematical signed overflow. Failure returns
status 1 without a store; success status 0 writes the result once. This ABI
does not distinguish invalid_shift from overflow in status 1. See
[proof-shifts.md](proof-shifts.md) for all-input derivation and scope.

The pinned object SHA-256 is
`31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13`.
`test_ir7_shifts.py` rejects all 640 individual bit mutations across both
complete symbol bodies, all 1,504 object-prefix truncations, all 80
symbol-prefix truncations, swapped operands/operators, noncanonical wire
headers and compound declarations. Source replay uses an exact trusted
compiler snapshot; agreement is necessary but does not independently prove
the compiler frontend. IR7 aggregate verification is still refused.

## Whole inventory of bounded local leaf results (IR1–7)

The separate `verify_inventory.py` entrypoint accepts canonical IR1–7
and inventories every declared function; it does not turn unsupported
profiles into proofs. It snapshots IR, source, object and explicitly
trusted compiler, invokes the existing source-replay gate **once** and
requires exact canonical IR bytes before listing any individual leaf.
A strictly bounded structural name/operation listing is checked in
full before making any leaf report. Each report retains its actual
independent `sentinel.check` profile, scope, status and hashes. The
older IR1-only `verify_module.py` interface is unchanged.

```sh
python3 tools/genesis/sentinel/verify_inventory.py --dur /path/to/trusted/dur-genesis \
    program.dur program.durir program.o
```

| Inventory status | Meaning | Exit |
| --- | --- | --- |
| ALL_LEAVES_VERIFIED | Every declared function individually meets a bounded leaf profile | 0 |
| PARTIALLY_VERIFIED | At least one bounded leaf verified and at least one not verified | 2 |
| UNVERIFIED | No bounded leaf verified, or input/provenance/structure refused | 2 |
| SOURCE_IR_MISMATCH | Trusted replay did not exactly reproduce supplied IR; no leaf reports | 3 |

Even ALL_LEAVES_VERIFIED is only a list of individual object-function
leaf results under their own stated ABI and architecture assumptions.
It is **not** a whole-program certificate, proof of arbitrary machine
code, linker correctness, runtime interaction, or additional object
symbols. Unsupported declarations remain visible as UNVERIFIED. The
inventory contains no single common machine proof profile: each leaf's
actual profile and proof scope are retained independently. A compiler
snapshot is explicitly trusted for source provenance; deleting,
fabricating or mutating input after snapshotting cannot change the
bytes used by individual leaf checks. The structural listing is not
a second complete frontend/type verifier.

Pinned fixture results after genuine replay in the Phase19 integrated
compiler: IR1 all-leaves 6/6, IR1 mixed profile 2/3, IR3 select 4/5,
IR5 div/rem 2/3, IR6 direct bitwise 4/5, IR6 composition 7/8, IR7
direct shifts 2/3. The extra plain main remains unsupported in those
later profiles. IR2 and IR4 valid canonical modules are listed with no
positive machine leaf proof. Mutating a shift function reduces IR7 to
one positive; mutating both yields zero. Changed source, malformed
inventory and replay mismatch produce no trusted positive reports.

## L4: bounded IR equivalence by neutral identities

`verify_ir_equivalence.py` is separate from L5 object leaf checking and
the inventory. It independently admits only an ordered pure scalar
stack expression, compares the normalized expressions structurally
and reports `VERIFIED_EQUIVALENT` or `UNKNOWN`. See
[proof-l4-neutral-identities.md](proof-l4-neutral-identities.md).
It does not optimize code or certify compiler output, native code or
whole modules.

```sh
python3 tools/genesis/sentinel/verify_ir_equivalence.py before.durir after.durir f
# Optional exact source provenance replay for both inputs:
python3 tools/genesis/sentinel/verify_ir_equivalence.py before.durir after.durir f \
  --dur /path/to/trusted/dur-genesis \
  --before-source before.dur --after-source after.dur
```

The proven statement is the same returned signed i64, or the same first
arithmetic trap category for every positional signed i64 argument.
Fuel, trace, operation/source offsets and performance are explicitly
excluded. This is a conservative equality check; disagreement of
normal forms or unsupported input is UNKNOWN, not a proof of
non-equivalence. Exit 0 only for VERIFIED_EQUIVALENT, otherwise 2.

## Typed IR8 L4 Boolean leaf

[Exact finite truth-table checker](proof-l4-ir8-bool.md) certifies only return equivalence for a bounded pure Bool leaf across every Boolean input (up to 256 tuples), not machine code.

The typed L4 verifier now supports canonical terminal Bool-only branch trees as a separate proof profile, exhaustively enumerating up to 256 input tuples. Legacy straight-line reports remain byte-identical. No integer arithmetic, calls, locals or machine proof.

## Phase32: opt-in checked constant L4 profile

`verify_ir_equivalence.py before.durir after.durir f --checked-constants`
uses a separate canonical typed IR8 all-i64 expression profile. It proves
only selected ordered value/first arithmetic trap equivalence with exact
closed total constant folding plus neutral identities. Divide/remainder by
zero, MIN/-1, invalid counts and overflow are not folded, and nonliteral
operands are not erased. The default v1/v2 report semantics are unchanged.
[Proof scope and assumptions](proof-l4-checked-constants.md). Finite
native/VM tests are controls, not proofs of machine or source correctness.

## Phase32: selected IR8 signed i64 ARM64 object leaves (L5)

`sentinel_typed_i64.py program.durir program.o function --source program.dur --dur /trusted/compiler`
admits only strict typed all-i64 leaf module inventory and exact LLVM19
thin ARM64 Mach-O layout with the `_dur8_` symbol namespace. Current
templates cover selected constants, argument copies, direct bitwise and
checked add/sub/neg; not Bool, arbitrary IR8, other machine layouts,
runtime or linked code. Source replay is optional and only binds exact
canonical lowering by the explicitly trusted supplied compiler.
[Proof scope and machine template argument](proof-l5-ir8-typed-i64.md).

## Phase33: independent typed i64 x86-64 System V ELF L5

`sentinel_typed_i64_elf.py program.durir program.o function --source program.dur --dur /trusted/compiler`
admits the same narrow typed signed i64 leaf IR but independently checks
exact x86-64 machine templates and ELF section/symbol/relocation ranges.
Not linked code, Windows ABI, all IR8 or whole-program certification.
[Proof scope](proof-l5-ir8-typed-i64-elf.md).

## Phase34: separate direct checked typed i64 L5 profiles

`sentinel_typed_i64_checked.py program.durir program.o function --target arm64-macos|x86_64-linux --source program.dur --dur /trusted/compiler`
admits direct checked multiplication, division/remainder and shifts with
strict complete object symbol interval checks and machine guards.
[Proof scope](proof-l5-ir8-typed-i64-checked.md).

## Phase35: ordered linear i64 local L4 profile

`verify_typed_i64_locals.py before.durir after.durir f` independently
compares all eagerly evaluated binding expressions in exact order plus
terminal return with bounded total constant and neutral rewrites.
No elimination of unused binding, substitution/inlining or reordering.
[Proof scope](proof-l4-ir8-i64-linear-locals.md).

## Phase36: independent bounded QF_BV solver profile

verify_typed_i64_smt.py before.durir after.durir --function f --dur /trusted/compiler --z3-library /trusted/local/libz3.so.4
independently validates a small pure typed i64 expression pair and builds
checked value/trap bitvector constraints. Explicit installed pinned
Linux x86-64 solver; solver-relative UNSAT, or concrete SAT counterexample
only after independent evaluation and actual trusted VM confirmation.
Missing solver/platform/incorrect pin and timeout are UNKNOWN.
[Proof scope and solver trust assumptions](proof-l4-ir8-i64-qfbv-z3.md).
