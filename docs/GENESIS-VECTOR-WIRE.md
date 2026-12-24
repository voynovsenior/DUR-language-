# Experimental DUR std.serialization signed vector module

`examples/genesis/vector_wire/vector_wire.dur` implements pure
`encode(IntVec) -> Result<Bytes,int>` and
`decode(Bytes) -> Result<IntVec,int>`. The existing DUR Next scalar byte
and immutable IntVec primitives are used; no foreign format library or new
crypto is introduced.

Canonical DVI1 wire format:

- Four ASCII bytes DVI1.
- Eight-byte little-endian signed i64 element count, 0..64 inclusive.
- Exactly count signed i64 little-endian values, in input order.
- Total length 12..524 bytes inclusive. No trailing bytes, unknown versions,
  alternative count encoding, compression or implicit coercions.

Error 40 means invalid size/count/length, error 41 means invalid magic for
an otherwise in-range length. Count and exact length are checked before
computing indexed reads. Encoder rejects vectors above 64 before emitting
payload. Decoder preserves full signed values, including MIN/MAX and
duplicates. Inputs are unchanged. Allocations use existing bounded host
value handles; this is a single bounded serialization operation, not a
full memory/reclamation guarantee. There is deliberately no authentication
or integrity proof implied by the canonical encoding.

The separate local demo reads a fixed `vector.dvi` file with storage read
capability and no writes. Adapter mode byte 1 means encode (one byte count,
then count signed LE i64 values); mode 2 means decode (complete DVI1 wire).
Mode 1 returns exact encoded lowercase hex, mode 2 returns count followed
by decoded decimal values; bad mode is error 42. A 65-element raw mode-1
fixture reaches encoder rejection. Absent capability/file returns main
-1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/vector_wire_oracle.py path/to/dur-next
```

Actual native encoder bytes and decoder values are checked independently
against Python struct. All counts 0..64, extremes, duplicates, full-width
random values, malformed size/magic/counts/trailing bytes, a separate pure
client, and absent capability/file are tested. The input fixture is checked
byte-for-byte after every execution. This is a reusable serialization
subset, not a complete standard library.
