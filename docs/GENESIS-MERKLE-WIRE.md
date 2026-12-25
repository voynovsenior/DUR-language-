# Experimental DMP1 inclusion proof envelope

This versioned fixed-size wire layers on the bounded Merkle SDK, without changing its hashing. An envelope is exactly 180 bytes: bytes 0–3 ASCII DMP1, 4–11 count (signed little-endian i64), 12–19 index (same), 20–51 commitment32, 52–179 four sibling hashes, bottom-up. Count 1–16 and zero-based index 0..count−1. No trailing bytes, alternative versions, variable-length fields, embedded root or implicit trust.

`encode(count,index,commitments)` creates precisely this envelope. `verify_claim(wire,expected_count,expected_index,expected_leaf,trusted_root)` requires caller-provided count, index, commitment and trusted root, checks envelope framing and equality of all claimed fields before invoking Phase49 Merkle verification. Errors 90/91/92 match Phase49, error 94 for malformed envelope. Validly formed but mismatching claim/proof returns false. Partial sibling subtrees are commitments, not reconstructed from absent leaves. This does not establish authenticity, authorization, privacy, consensus or time.

Native read-only `wire_demo.dur` uses `merkle.dmw`: ASCII DMW1, mode byte, count and index i64 LE; mode 1 concatenated commitments, mode 2 expected commitment32 + trusted root32 + DMP1 envelope. Output WIRE hex/MATCH/MISMATCH/ERR. Error 93 demo framing. No permission/file: -1/-2. Tests independently derive reference root and proof envelope with Python hashlib, feed actual native encoder output to the verifier, check every valid count and index, changed fields and malformed frames. No real user data used.

```sh
python3 tools/genesis/qa/merkle_wire_oracle.py path/to/dur-next
```
