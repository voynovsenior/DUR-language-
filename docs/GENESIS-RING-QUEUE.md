# Experimental bounded single-threaded integer FIFO queue

Native pure DUR `ring_queue` adds a deterministic FIFO collection distinct from sorted collections/vector wire. Fixed capacity 1..16 signed i64 elements; immutable byte-state API `create`, `length`, `front`, `push`, `pop`. `push` returns new state; `front` does not mutate; `pop` returns one atomic functional pair (value and new state) in a DQP1 envelope. Full push and empty front/pop return explicit errors; cannot overwrite or silently drop items. Old state unchanged. This is a functional ring representation, not an in-place constant-time data structure (bounded byte copying/validation), concurrent channel, thread-safe queue, blocking runtime or lock-free primitive. No external writes or locks.

Canonical state DQR1 ASCII, capacity/head/count bytes, exactly `capacity` signed LE i64 slots in physical order (length 7+8×capacity, 15..135). Head <capacity, count ≤capacity; occupied slots traverse increasing indices modulo capacity. All unoccupied slots must be zero; empty state also requires head=0. Occupied zero is valid, because occupancy is determined by head/count, not sentinel values. Pop clears freed slot; final pop canonicalizes head=0. Encodings specify physical state, so distinct nonempty head positions can represent the same logical sequence. Pop output DQP1 ASCII + popped i64 LE + exact DQR1 next state. Errors120 invalid/noncanonical ring wire,121 capacity,122 full,123 empty.

Read-only native demo `queue.dqf`: ASCII DQF1, mode byte (1 create,2 push,3 pop,4 front,5 length), signed LE i64 argument (capacity for create, value for push, zero otherwise), followed by DQR1 state except create (no trailing bytes). Error124 malformed framing. Outputs QUEUE or POP lowercase hex, FRONT/LENGTH decimal, ERR, or -1/-2 absent capability/file. Independent Python deque oracle tests all capacity/head/count combinations, signed extremes, occupied zero, malformed state, dirty vacant slots, full/empty errors, actual native replay of returned state through fill/drain/refill and wraparound; native never writes fixture.

```sh
python3 tools/genesis/qa/ring_queue_oracle.py path/to/dur-next
```
