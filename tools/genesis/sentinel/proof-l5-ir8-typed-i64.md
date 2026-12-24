# Sentinel L5 — IR8 i64 leaf, ARM64 Mach-O v1 (experimental)

Profile ID: `dur3-l5-ir8-i64-leaf-macho-arm64-v1`.
This is a finite **selected object-function** translation-validation profile,
not verification of the full typed backend, optimizer, compiler, linked image,
program, source semantics or source provenance. Every instruction in the
selected symbol interval must match a complete template derived from its
admitted IR. The checker never executes the object. No native ARM64 execution
is asserted by the cross-compiled object fixture.

## Admission and ABI assumptions

The independent parser accepts exact ASCII `DURIR 8 i64-bool-checked`, canonical
ordered distinct function names, canonical source spans, all-i64 signatures,
0–2 typed i64 parameters, at most 64 functions and at most four body rows per
function, including an explicit terminal `ret`. Root `main` must be a nullary
`const 0; ret`. Every function declaration must fit the independently enumerated
language below; only the selected machine symbol is certified. Unlisted bodies,
Bool arguments/results, joins, calls, locals, arbitrary arithmetic, shifts,
division/remainder, multiplication and unsupported constant materializations
are refused. This boundary is intentionally narrower than legal IR8.

On baseline little-endian ARM64 macOS, the trusted caller obeys AAPCS64:
`X0..X(n-1)` are signed i64 bit patterns, `Xn` contains a valid writable,
8-byte aligned output pointer, `X30` is a valid return address. The typed
backend's `dur8_*` ABI returns i32 status in `W0`: zero on successful store,
one on checked arithmetic fault with no output store. The output must be
ordinary writable memory; no claim about memory validity, aliasing with code,
interference/concurrency, signals, calling environment, return address,
execution fuel or trace. Argument count and symbol namespace are not inferred
from unrelated object bytes.

## Machine interpretation

* Nullary constant 0: `MOV X8,X0` preserves the output pointer; `MOV W0,WZR`
  sets zero success, `STR XZR,[X8]` writes eight zero bytes, `RET X30` returns.
  A positive constant `k` in 1..65535 admits only the equivalent complete
  five-instruction template adding `MOVZ W9,#k`, zero-extending `W9` to `X9`,
  and `STR X9,[X8]` instead. Another equivalent materialization is deliberately
  refused. The zero `main` and positive 42 are pinned actual fixtures.
* `arg 0; ret` with one argument: preserve `X0` into `X8`, zero status,
  store `X8` to unmodified `X1`, return. `arg 1; ret` with two arguments:
  zero status, store unmodified `X1` to unmodified `X2`, return.
* Direct `arg 0; arg 1; bitand/bitor/bitxor; ret`: `AND/ORR/EOR X8,X0,X1`
  operate on every signed i64 bit pattern exactly; zero status, single
  `STR X8,[X2]`, return. Direct unary `bitnot` uses `ORN X8,XZR,X0` (`MVN`),
  storing at `X1` on success. No arithmetic trap or flags in these paths.
* Direct `arg 0; arg 1; add/sub; ret`: `ADDS/SUBS X8,X0,X1` set `V` iff the
  mathematical signed sum/difference is outside i64. `B.VC` at byte 4
  targets byte 16 exactly. Failure path (`V=1`) sets `W0=1` and returns
  without any memory write. Success path (`V=0`) sets `W0=0`, stores the
  exact result bits at `X2` and returns. Unary `neg` uses `NEGS X8,X0`
  (`SUBS X8,XZR,X0`), same branch structure, success store at `X1`;
  signed overflow iff `X0` is INT64_MIN. In each checked template, only
  volatile `X0`, `X8` and NZCV, and the success output, may change.

The complete patterns cover exactly 12/16/20/28 bytes (no suffix accepted).
`RET` is the specific `RET X30` encoding, all loads/stores are absent except
the one specified successful `STR`, `SP` and callee-saved registers are
untouched. No external calls, relocations or arbitrary control paths.
This is a direct instruction argument, not a proof from samples alone.
One-bit mutations are rejection controls, not a substitute for the argument.

## Mach-O boundary

The profile admits only the exact narrow LLVM19 relocatable envelope: thin
baseline ARM64, `MH_OBJECT`, four known load commands, disjoint text and
compact-unwind sections, pure executable text with zero relocations,
macOS build-version command, external definitions `_dur8_` matching the
ordered IR inventory, exactly two expected local section symbols and no
extra/undefined/alias symbols. Metadata and all table ranges are bounded,
nonoverlapping; selected entry is unique, aligned, in section; the following
entry or text end fences the checked bytes. The entire selected interval
must equal its template. Unwind bytes/relocations are bounded away from text
but their contents and later interpretation by a linker are **not verified**.
The profile does not certify other symbol intervals on a selected success.
Legacy `sentinel.py` profiles and their semantics remain unchanged.

## Reproduction

Fixture source `fixtures/typed-i64-leaves.dur`, exact canonical IR8
`fixtures/typed-i64-leaves.durir`, LLVM19.1.7 Mach-O bytes
`fixtures/typed-i64-leaves.macho.b64` (decoded SHA256
`69e7229ede0112f6fb86c917b46ac2dc6d35d281459c74894ef1a31e6d0ecde9`).
Reference generation snapshot checksums (historical fixture provenance, not
hard-coded trust requirements for subsequent source replay):

* DUR compiler binary: `8c09904f124c8d69580fb2b3b30ff2a7d169e5bc3bc7710978d2e8921b047cb9`
* LLVM19 `llc` binary: `757877e6d5dd8bd9607a1515284e8ff39c8acb784b5f0ed789187531129cd790`
* Fixture source: `21f25c49fe557acb71181f39e52332cc6139af4e4916847325b71068ab4bd0cb`
* Canonical IR: `ed3f3e9ee072d992a5dfe5fe40e669f5db7e7364b30cd67234d15292a8a37193`

Use an explicitly trusted `dur-genesis` and LLVM19 binary:

```sh
"$DUR" typed ir fixtures/typed-i64-leaves.dur > /tmp/typed-leaves.durir
"$DUR" typed llvm fixtures/typed-i64-leaves.dur --target arm64-macos > /tmp/typed-leaves.ll
"$LLC" -filetype=obj -O2 /tmp/typed-leaves.ll -o /tmp/typed-leaves.o
python3 sentinel_typed_i64.py /tmp/typed-leaves.durir /tmp/typed-leaves.o add \
  --source fixtures/typed-i64-leaves.dur --dur "$DUR"
GENESIS_SENTINEL_DUR="$DUR" GENESIS_SENTINEL_LLC="$LLC" \
  python3 -m unittest -v test_sentinel_typed_i64
```

Without `--source`/`--dur`, the CLI only validates the IR-to-object function.
With both, the optional separate source replay snapshots the trusted compiler,
source, IR, object, compares actual compiler-emitted **typed** canonical IR
byte-for-byte, and records hashes. This still does not independently verify
frontend semantics. Mismatch exits 3; unsupported or failed proof exits 2;
`VERIFIED_LEAF` exits 0. No automatic fallback to legacy machine profiles.

The actual pinned object contains 11 selected fixture leaves totaling 212
machine bytes; every 1,696 single-bit mutation within its selected interval
was refused, as were every truncated object prefix for all 11 symbols
(15,488), altered metadata and unsupported IR. Native compiler canonical
replay and `llc -O2` regeneration were byte exact on LLVM 19.1.7 Linux
cross-compile to ARM64 Mach-O. This is not a physical macOS execution test.
