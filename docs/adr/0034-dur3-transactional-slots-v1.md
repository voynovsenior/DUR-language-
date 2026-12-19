# ADR 0034: caller-seeded transactional integer slots

Status: bounded development ABI `dur3-transaction-v1`, distinct from the frozen `dur2-integer-v1`. No external host calls, storage opcodes, authentication, deployment policy, scheduler, consensus agreement, or durable ledger is implied.

## Programs and snapshots

The program has magic `44 55 52 33` (DUR3). The rest of the wire is the same byte layout as the DUR2 profile: little-endian u32 slot count (0..256), the same typed i64 instructions and operand widths, and one final zero sentinel (not an instruction). The same 100,000-byte, 10,000-instruction and verifier-work limits apply. The generic `dur verify` and `dur run` are unchanged and do not admit this transactional wire. Verify under the explicit `verify_dur3` API. A DUR2 artifact is not silently treated as a state transaction; no DUR3 source compiler is added here.

Supply exactly the declared number of signed i64 slots when calling the verified program. Each slot is initialized at entry from that caller-supplied snapshot; registers still start undefined. Every read remains verified for its exact slot and type. Each invocation works on a fresh private copy of state; all values are little-endian two's-complement i64 on wire. Ordinary load and store refer to this staged array, never to the caller's memory, a file, or a device. A normal return includes the return integer and every slot in its original positional order. A runtime trap, including exhaustion, returns only trap metadata and fuel used; the staged state is discarded in full. An invalid budget, wrong slot count or invalid wire is a request/verification error, not an execution outcome.

Canonical snapshot wire: ASCII `D3S1` (bytes `44 33 53 31`), u32 little-endian count, then exactly count little-endian i64 values in index order. Total length is exactly `8 + 8 * count` (8..2056 bytes); no missing values, unused padding or trailing data. The decode and encode helpers reject oversized, malformed or misframed state. Programs use numeric slot indices, not dynamically looked-up names.

## Meter and explicit file wrapper

Tariff and numerical outcomes are identical to the DUR2 integer meter in ADR 0032. All instructions cost one unit charged before evaluation. The maximum accepted budget is 1,000,000, CLI default 10,000, and a zero budget is a valid request. Codes are 1 for fuel exhausted (at the next, uncharged instruction), 2 for i64 overflow, 3 for divide/remainder by zero. Every reported pc and byte offset is zero-based.

`dur run-dur3-v1 PROGRAM INPUT_STATE OUTPUT_STATE [--fuel N]` reads explicit regular files, never updates the input, and only publishes a new output file on normal return. A returned snapshot is synced to a private same-directory staged file and published with a hard link that fails if the destination already exists. The explicit destination never shows a partly written state. Filesystems without a supported hard link fail closed rather than falling back to overwriting or streaming the destination. Use an ordinary trusted directory; the wrapper does not promise directory-entry persistence across power loss or a distributed commit. Traps create no output file and leave an existing destination intact.

Valid execution outcomes both exit 0 and emit one JSON record; validation/publication errors exit nonzero with no outcome record. As with other explicit-file commands, disconnecting stdout cannot roll back a completed publication. JSON integer tokens require exact i64 interpretation; JSON is not the canonical snapshot encoding.

```json
{"profile":"dur3-transaction-v1","outcome":"committed","value":42,"fuel_used":5}
{"profile":"dur3-transaction-v1","outcome":"rolled_back","trap":1,"pc":4,"offset":40,"fuel_used":4}
```

Reproduce a commit with the tiny fixture:

```sh
python3 examples/dur3_transaction.py vm-example
dur run-dur3-v1 vm-example/increment.durb vm-example/input.d3s vm-example/output.d3s --fuel 5
```

This commits slots `[42, 7]`, returns `42`, and uses five units. With `--fuel 4` and a new output path the VM executes the slot write, exhausts fuel before return, and creates no snapshot.
