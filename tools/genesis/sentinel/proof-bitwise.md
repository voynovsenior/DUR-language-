# Independent direct-bitwise leaf argument (IR6)

Scope: baseline ARM64 Mach-O relocatable function selected by symbol, valid
ordinary call with one or two signed i64 bit-pattern inputs, aligned writable
non-code output pointer as last argument, valid return address. No proof of
source lowering (replay is separate), link/load behavior, full program,
general IR6 arithmetic, or the checker implementation itself.

Each fixture is generated from trusted DUR source by the experimental IR6
compiler and LLVM 19.1.7 optimized for arm64-macos. Exact 16-byte intervals
must match all four instruction words, including register, shift and width
fields; a semantically equivalent but differently encoded optimization is
conservatively rejected.

| Selected IR operation | Offset 0 (word) | Offset 4 | Offset 8 | Offset 12 |
| --- | --- | --- | --- | --- |
| bitand | AND X8,X0,X1 (8a010008) | MOV W0,WZR (2a1f03e0) | STR X8,[X2] (f9000048) | RET X30 (d65f03c0) |
| bitor | ORR X8,X0,X1 (aa010008) | same | same | same |
| bitxor | EOR X8,X0,X1 (ca010008) | same | same | same |
| bitnot | ORN X8,XZR,X0 (aa2003e8, MVN alias) | same | STR X8,[X1] (f9000028) | same |

For every pair of 64-bit patterns, the first instruction in each of the three binary templates computes
exactly their bitwise AND, inclusive OR and exclusive OR, respectively,
with a zero shift. For every single pattern, ORN with XZR yields
`0 | ~X0`, its 64-bit complement. These are total operations on the 64
bit positions. Reinterpreting the resulting pattern as signed two's
complement matches the IR6 definition without overflow, including the
minimum signed integer. No flags are read or written by these encodings.

After the logical operation X8 is the exact result. MOV W0,WZR produces
status 0 (and zero-extends to X0) without touching X8 or the output pointer;
STR X8,[X1 or X2] writes exactly eight bytes at zero offset through the
unchanged original output pointer. RET X30 ends the only possible path
through the original return register. No branch, arithmetic trap, load,
stack change, or additional memory store is admitted. No callee-preserved
register, SP or LR is changed. The valid-caller assumptions are essential.

The object parser requires thin baseline ARM64 Mach-O, explicit external
definition and regular pure-instruction text section with no relocations.
The direct-bitwise IR parser checks all declarations for its bounded grammar
before selecting one. Plain declarations are admitted structurally but not
certified in IR6. The selected symbol interval must be exactly 16 bytes.
The report is local to this interval and its ABI; linked code and all other
functions remain outside the claim.

## Reproducible evidence

Trusted fixture source `fixtures/bitwise.dur` and canonical `bitwise.durir`.
LLVM 19.1.7 object is stored in `fixtures/bitwise.macho.b64` only for
verification; decoded SHA256:

`00b355c2a50e94af74498ed99b8239654c126d8ce0e65f3fb0dc0afd82a43a58`

Compiler used to generate fixture: SHA256
`aae2fd0d373c26e9698d59a2f5a309ca87da565318881cad1476a1d4861760cf`,
Linux x86-64 build from IR6 checkpoint.

```sh
dur-genesis ir tools/genesis/sentinel/fixtures/bitwise.dur --out /tmp/bitwise.durir
python3 tools/genesis/llvm/build_object.py tools/genesis/sentinel/fixtures/bitwise.dur \
    --dur /path/to/dur-genesis --target arm64-macos --out /tmp/bitwise.o \
    --llvm-bin /path/to/llvm/bin
python3 tools/genesis/sentinel/sentinel.py /tmp/bitwise.durir /tmp/bitwise.o and_bits
GENESIS_SENTINEL_DUR=/path/to/dur-genesis python3 -m unittest discover \
    -s tools/genesis/sentinel -p 'test_*.py'
```

Four positive leaf checks plus 512 single-bit machine instruction
mutations, complete object-prefix truncation controls, IR scope and name
mutations, and exact source replay controls passed. All 58 old/new Sentinel
unit test groups passed, including denial of IR6 whole-module proof.

The same fixture was cross-generated separately for arm64-linux. Its
disassembly contained the same exact selected words; an ELF executable
linked against `fixtures/bitwise-linux-probe.s` passed eight fixed calls
under QEMU. This is a separate empirical Linux execution check and not
Mach-O execution, physical Apple Silicon validation, or a proof for all
arguments. The finite-path argument above, not the eight test calls,
establishes the conditional direct-leaf claim.

```sh
python3 tools/genesis/llvm/build_object.py tools/genesis/sentinel/fixtures/bitwise.dur \
    --dur /path/to/dur-genesis --target arm64-linux --out /tmp/bitwise-linux.o \
    --llvm-bin /path/to/llvm/bin
llvm-mc -triple=aarch64-unknown-linux-gnu -filetype=obj \
    tools/genesis/sentinel/fixtures/bitwise-linux-probe.s -o /tmp/probe.o
ld.lld -m aarch64linux -static -e _start /tmp/probe.o /tmp/bitwise-linux.o -o /tmp/probe
qemu-aarch64 /tmp/probe
```
