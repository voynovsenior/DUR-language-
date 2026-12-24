# IR6 independent per-bit equivalence for bounded compositions

## Admission and trusted assumptions

The selected function has 1–3 i64 arguments and 2–8 operations from
`bitand`, `bitor`, `bitxor`, `bitnot`. A stack interpretation accepts
only canonical `arg 0/1/2` and the four logical operators; it checks stack
underflow, index and final-stack validity. A selected composition has at most
17 IR rows. All declarations are checked within the bounded canonical grammar,
with sorted unique functions, valid names, spans and zero-argument main.
Plain surrounding declarations are allowed but are not part of this proof.
Calls, constants inside a composition, shifts, references, branches, checked
arithmetic and arbitrary control-flow graphs are rejected. The old exact
direct-leaf profile remains unchanged.

The independent object parser requires a thin baseline little-endian ARM64
Mach-O relocatable object, a regular pure-instruction section, no relocation
in the selected section and a single explicit external symbol. This does
not certify object linking or metadata. The complete selected symbol
interval is 4-byte aligned and contains at most 32 instructions. We assume
an ordinary call with all input bits in X0..X(argc-1), an aligned writable
8-byte non-code pointer in X(argc), and a valid X30 return address. The
decoder and ARM instruction semantics, symbol-boundary parser, host Python
runtime and the proof's validity are part of the TCB. No compiler-source
verification or proof-assistant certificate is asserted.

## Why the per-bit proof is exhaustive

For argc=n, the table is a bitset of length 2^n, where bit j is the result
for assignment `((j>>0)&1, ..., (j>>(n-1))&1)`. The IR stack evaluates
input tables and uses table-width AND, OR, XOR and complement. The truth
table is the complete Boolean function, not a random test sample.

Independently, the machine interpreter maintains a table for each proven
value register. For an admitted 64-bit unshifted logical instruction,
the decoded source registers select tables, N selects optional right-operand
complement, and opc selects conjunction, inclusive disjunction or exclusive
disjunction. XZR is the all-zero table. Machine and IR tables use the same
input ordering. The instruction mask constrains sf=1, fixed logical
shifted-register opcode, shift=LSL, imm6=0. opc=3 (flag-setting) is rejected.
Opcodes outside this exact decoder are rejected; there is no fallback to
native execution.

As no accepted instruction mixes bit positions, each of the 64 result
positions is the same Boolean function on the input bits at that position.
Induction over the stack and separately over the straight-line instruction
sequence establishes the table meaning. Equality of the store and expected
tables entails equality for **all** assignments of all 64*n input bits.
This proof includes every signed input pattern, including INT64_MIN.
Bitwise arithmetic is total, independent of signedness.

The exact MOV W0,WZR instruction sets the full X0 table to zero by
architectural zero extension. Other accepted logical instructions may also
establish zero if their symbolic result equals the all-zero table. Values
may be written only to X0–X15 excluding the out pointer. The pointer is
never inserted into the value environment: reading it as input to a logical
operation fails. The only memory operation permitted is exactly one
64-bit STR at offset zero through that original pointer. The STR data table
must equal the IR result. RET X30 must be the final instruction, after the
matching output store and with X0 established as zero. No flags, loads,
additional memory writes, branches, SP, LR or callee-preserved register
modifications occur in admitted paths. All conclusions depend on these
ABI and memory assumptions.

## Actual fixture and finite negative controls

Pinned source `fixtures/bitwise-compose.dur` includes seven fixtures:
AND-NOT, OR-NOT, XOR-NOT, a three-input composition, NAND, cancellation to
one argument, and double complement. Generated through the exact
`3775130` source compiler and LLVM 19.1.7 optimized arm64-macos.
Linux host build compiler SHA-256:

`bfeba9a2135e189ba4abc44c9eba29d1c613dbab5f8c165b22c2cbd49fd21310`

Pinned decoded Mach-O `fixtures/bitwise-compose.macho.b64` SHA-256:

`36f542dfe42d85f3ddd4437122eaed2dbcd6a58150f7d0e7d252514a071561c0`

| Leaf | Instructions | Result |
| --- | ---: | --- |
| and_not | 4 | VERIFIED_LEAF |
| or_not | 4 | VERIFIED_LEAF |
| xor_not | 4 | VERIFIED_LEAF |
| mix_three | 6 | VERIFIED_LEAF |
| nand_bits | 5 | VERIFIED_LEAF |
| simplify | 3 | VERIFIED_LEAF |
| twice_not | 4 | VERIFIED_LEAF |

The independent Boolean product oracle checks the expected table in tests.
All 960 one-bit instruction mutations were tried: 952 refused, exactly
eight semantically equivalent accepted. Seven replace MOV W0,WZR with the
equivalent zero-producing ORR X0,XZR,XZR. One changes the first AND in
`(a&b)|(a^c)` to `(c&b)|(a^c)`: when a!=c the XOR is already 1,
and when a==c the AND is unchanged. The truth-table proof thus properly
accepts semantic equivalence, not simply byte identity. No mutation count
alone makes the proof universal.

The test suite also checks all truncated symbol ranges and 7952 truncated
Mach-O prefixes (1136 bytes × seven functions), trailing instructions,
duplicate stores, early RET, wrong memory offset, invalid opcodes and
unsupported IR. Tests replay the exact source to canonical IR and reject
a changed source. Whole-module proof is still refused. The existing
direct-leaf profile still rejects the exact direct-template byte mutation
even though the new composition decoder can prove an equivalent program.
All 63 Sentinel test groups pass, with real source replay enabled.

```sh
dur-genesis ir tools/genesis/sentinel/fixtures/bitwise-compose.dur --out /tmp/compose.durir
python3 tools/genesis/llvm/build_object.py tools/genesis/sentinel/fixtures/bitwise-compose.dur \
    --dur /path/to/dur-genesis --target arm64-macos --out /tmp/compose.o \
    --llvm-bin /path/to/llvm/bin
python3 tools/genesis/sentinel/sentinel.py /tmp/compose.durir /tmp/compose.o mix_three
GENESIS_SENTINEL_DUR=/path/to/dur-genesis python3 -m unittest discover \
    -s tools/genesis/sentinel -p 'test_*.py'
```

A separately generated ARM64 Linux object was linked statically with
`fixtures/bitwise-compose-linux-probe.s`, then executed under QEMU 10.0.13.
All seven fixed direct calls (including sign-bit inputs) passed. This is
Linux ELF emulation, not a native macOS run, not Mach-O execution, and not
evidence of proof for other code or x86-64.
