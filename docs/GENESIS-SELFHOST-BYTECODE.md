# Self-hosting milestone: CIB1 constant bytecode

The existing Phase41 typed constant IR is now serialized by DUR source into
a canonical bounded byte sequence. No previous lexer/parser/static command
changes. CIB1 is a new experimental constant-only format, not DVM or .durir.
No native machine code, arbitrary program execution, or cryptographic
authentication is implied.

Wire: literal ASCII CIB1 (43 49 42 31), one unsigned byte instruction count
1..64, followed by that many instructions. Opcode 01 (PUSH_I64) carries one
signed little-endian 8-byte integer restricted to 0..999999999; 02 ADD_I64,
03 SUB_I64 and 04 MUL_I64 carry no data. No padding or trailing bytes. Decoder
requires 5..581 total bytes, a correct magic/count, exact instruction bounds,
supported literal/opcode, sufficient stack operands and one final stack value.
On valid input it re-encodes and compares exact bytes, then uses the Phase41
static inspector to report the constant or first checked i64 overflow. It
does not run arbitrary source or generated host machine code.

    dur-next build examples/genesis/selfhost/return_emit.dur ./return-emit
    dur-next build examples/genesis/selfhost/return_inspect_wire.dur ./return-inspect
    python3 tools/genesis/qa/return_bytecode_oracle.py ./return-emit ./return-inspect

Emitter reads fixed local source.dur and returns CIB1 followed by hexadecimal
canonical wire. Inspector reads fixed local program.cib and returns the
Phase41 IR and static result/trap report. Both require local read authority,
never write input, and reject missing authority/file with -1/-2. Example:
source "return (3+4)*6;" emits header/count then PUSH 3, PUSH 4, ADD, PUSH 6,
MUL; inspector reports RESULT 42. A different valid byte sequence may describe
a different valid expression; canonical validation is not tamper evidence.

Independent Python oracle uses regex lexical spans, recursive descent,
struct.pack('<q', ...) and arbitrary-precision arithmetic. It checks full
emitted bytes, independently derives expected static results/first overflow,
and compares exact malformed wire refusals including every count and opcode
byte and all truncated prefixes of a valid example.
