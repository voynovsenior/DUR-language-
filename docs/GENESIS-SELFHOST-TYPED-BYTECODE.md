# Self-hosting milestone: canonical typed binding bytecode CIB2

CIB2 is a separate, versioned portable format for the Phase45 typed
immutable binding subset. CIB1 remains untouched and intentionally cannot
be decoded as CIB2. All previous commands remain unchanged. The new
DUR-written emitter and inspector produce/accept canonical byte strings
and do not compile or execute arbitrary input, host code, or DVM bytecode.

Wire starts ASCII CIB2 (43 49 42 32), then one unsigned byte instruction
count (2..73). Each instruction begins with one unsigned byte opcode:

| Code | Instruction | Operand encoding |
|---|---|---|
| 1 | PUSH_I64 | signed 8-byte little-endian i64, range 0..999999999 |
| 2,3,4 | ADD, SUB, MUL i64 | none |
| 5 | PUSH_BOOL | one byte, 0 or 1 |
| 6,7 | EQ, NE | none; operand type inferred and checked |
| 8,9,10,11 | LT, LE, GT, GE i64 | none |
| 12 | LOAD | one byte slot; type from previously bound slot |
| 13,14 | BIND_I64, BIND_BOOL | one byte sequential slot |
| 15 | RETURN | none; type from single stack value |

Wire length is bounded to 5..662 bytes; no padding or trailing data.
Decoder reads exactly the declared count, then independently validates the
typed stack, argument domains, max 32 stack depth, at most eight sequential
immutable slots, in-range initialized loads, declared binding types and
one final return. No implicit Bool/i64 coercion. Encoder likewise validates
typed IR before producing bytes. Inspector re-encodes and requires exact
canonical equality, then invokes the Phase45 checked constant inspector
for typed IR and first-overflow result. Arithmetic is not performed during
format/type validation. Structural wire refusals are distinct from typed
IR refusals; type diagnostics name zero-based instruction index.

    dur-next build examples/genesis/selfhost/typed_binding_emit.dur ./emit
    dur-next build examples/genesis/selfhost/typed_binding_inspect_wire.dur ./inspect
    python3 tools/genesis/qa/typed_binding_bytecode_oracle.py ./emit ./inspect

Emitter reads fixed source.dur and returns CIB2 plus hexadecimal bytes.
Inspector reads fixed program.cib2, then produces TYPED-BIND-IR-v1 report.
Both require read authority and return -1/-2 for missing authority/file.
No arbitrary paths/network/input writes. A valid alternate wire may encode
different valid semantics; canonical validation is not tamper evidence
or cryptographic signing. No promise of general .durir, DVM compatibility,
machine code, or formal proof.

Independent oracle derives byte encoding from the separate recursive
source/type parser and Python bigint evaluator, uses struct.pack/unpack
little-endian i64, and independently parses and type-checks malformed
wire fixtures (truncation, count/opcode bytes, wrong magic, trailing data,
invalid literal/slot/type/return). Negative controls mutate the decoder.
