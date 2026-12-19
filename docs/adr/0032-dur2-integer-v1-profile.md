# ADR 0032: frozen DUR2 scalar execution profile v1

The identifier is `dur2-integer-v1`. Freeze this bounded VM behavior and tariff, not DUR Next native code generation, host APIs, blockchain consensus, or the compiler's full stable-release claim. This records the existing DUR2 wire layout from ADR 0030. A materially different wire, runtime arithmetic, trap code or fuel tariff requires a new profile identifier; readers must not reinterpret a file under a silently changed tariff.

## Wire and tariff

The wire starts with `44 55 52 32` (ASCII DUR2), then a little-endian u32 local count (0..256), at least one instruction, then a single final `00` sentinel. No trailing data. An instruction ordinal is zero based, excludes the header and sentinel, and is not a byte offset. Register/slot/target operands are little-endian u32; constants are two's-complement little-endian i64. Each value instruction writes its own ordinal's i64 register. Only an earlier ordinal may be named as an input register. Local slots are 0-based. Values/locals remain set until overwritten, but all reads must be proved definitely initialized on every path from entry, including backedges and first entry. Cycles, including a self-jump, are allowed; targets must name existing instructions. Structural dead code, structural fall-through, bad operands and malformed framing are invalid before execution begins.

| Hex opcode(s) | Operand order | Effect | Fuel |
| --- | --- | --- | ---: |
| 00 | None | Wire terminator; never executes | 0 |
| 01 | literal | Define i64 register | 1 |
| 02 | register | Copy register | 1 |
| 03 | register | Checked negate | 1 |
| 04 | condition, target | On zero jump to target, otherwise next ordinal | 1 |
| 05 | target | Jump | 1 |
| 06 | register | Return | 1 |
| 07 | slot | Load local into register | 1 |
| 08 | slot, register | Store to local; no register output | 1 |
| 2b, 2d, 2a, 2f, 25 | left, right | Checked i64 add, subtract, multiply, divide, remainder | 1 |

Limits: 100,000 wire bytes, 10,000 instructions, up to 256 slots, and 20,000,000 verification word-steps, with each dequeued fixed-point processing iteration charging `2 + 3 * ceil((instruction_count + local_count)/64)`. On each reachable worklist step enqueue newly discovered/changed states in successor order (fallthrough before branch, duplicate fallthrough removed). Initial entry state is empty, the FIFO queue starts at ordinal zero, and joins intersect defined sets. Arithmetic uses exact i64 checked behavior. Division truncates toward zero; a nonzero remainder has the dividend's sign. Negating the minimum i64, an out-of-range arithmetic result, and dividing/remaindering minimum i64 by -1 trap as integer overflow. Dividing or remaindering by zero traps as zero divisor.

Fuel is an unsigned 64-bit request in 0..1,000,000, default 10,000 via CLI; invalid limits are request errors with no execution. An instruction's unit is charged **before** its effect, including return or arithmetic failure. If no unit remains, the next instruction does not execute or cost fuel. Report the exact consumed fuel, not remaining fuel. Every invocation starts with fresh state; verification and execution perform no host operation or external mutation.

| Nonzero trap code | Meaning | Reported location |
| ---: | --- | --- |
| 1 | Fuel exhausted | Next instruction, not charged |
| 2 | i64 integer overflow | Failing instruction, already charged |
| 3 | Zero divisor (division or remainder) | Failing instruction, already charged |

Traps carry zero-based `pc` and byte `offset`; offset is from the start of the entire wire, including its 8-byte header. Invalid wire/request is not a runtime trap and produces no execution outcome.

## Interface

The Rust boundary is `bytecode::verify_dur2` followed by `VerifiedDur2::execute_metered`. It accepts DUR2 only. The additive CLI is `dur run-dur2-v1 FILE.durb [--fuel N]`. A valid execution emits exactly one JSON record on stdout and exits 0, including a trapped execution. Invalid verification/request exits nonzero and emits no record. Example records:

```json
{"profile":"dur2-integer-v1","outcome":"returned","value":-7,"fuel_used":7}
{"profile":"dur2-integer-v1","outcome":"trapped","trap":3,"pc":2,"offset":26,"fuel_used":3}
```

JSON values and offsets are integer tokens, without floating-point coercion. Consumers must read `value` as a signed 64-bit integer, even if their default JSON number type cannot represent all i64 values precisely. The record is a diagnostic/replay interface, not a canonical transaction serialization. Existing `dur run` still reports an unsuccessful runtime trap as an error; its compatibility messages and DUR0/DUR1 behavior are unchanged. Rust/native backend outputs have a different meter and are outside this profile.
