# Experimental DUR bounded record-chain verification and functional append

This pure DUR Next SDK extends the Phase46 `integrity_sdk.record_head`
primitive. The caller supplies both an independently trusted start/previous
head and independently trusted final head, plus first sequence number.

DCL1 canonical wire: ASCII magic DCL1, signed little-endian i64 count
0..16, then exactly count records of 72 bytes: signed LE i64 sequence,
32-byte payload commitment, 32-byte recorded head. Total 12..1164 bytes;
no trailing bytes or implicit count conversion. The first sequence is
nonnegative, records must be contiguous, and overflow is rejected before
adding an index.

- `empty_chain()` emits canonical zero-count bytes.
- `verify_chain(wire,first,previous,expected_final)` validates header/count,
  exact length, index range and every sequence/record head. Each head
  is recomputed from Phase46 SHA-256 domain separation, the previous
  recomputed head, sequence and commitment. The final head must equal
  the caller pin even for empty chains (then previous must equal final).
  A validly formed mismatch returns Ok(false).
- `append_record(wire,first,previous,expected_final,commitment)` verifies
  the *existing* chain with the same trusted pins before appending. It
  returns a new canonical wire; the old record bytes are preserved,
  count increments once, and next sequence/head is computed exactly.
  The original input remains unchanged. Capacity is 16. Sequence MAX
  is allowed for the last record but cannot have a successor.

Error 80 malformed wire, 81 wrong pin/commitment length, 82 out-of-range
sequence, 83 existing chain mismatch during append, 84 capacity full.
Malformed stored sequence or head mismatch returns false during verify.

**Trust boundary:** this demonstrates a bounded immutable append operation
and independent-pinned chain verification, not a durable append-only
storage service. Truncation/reordering/bit mutation or full-history
rehashing cannot satisfy an unchanged trusted final pin except via a hash
collision. If an attacker replaces the caller's trusted pins, this module
does not authenticate them. No signatures, consensus, privacy guarantee,
network, durable storage, or trusted clock. Record inputs contain only
commitments (not raw payload), but surrounding metadata may still be sensitive.
Caller controls pins and sequence, durable persistence, access policy,
and commitment salt management. No formal certification claim.

Sample local adapter reads only `chain.dcf` through read capability, no writes.
DCF1 magic, operation byte 1 verify / 2 append, first signed i64 LE,
previous32, final-pin32, then for append commitment32, followed by full
DCL1 wire. Bad adapter framing/error is 85; output MATCH/MISMATCH or
CHAIN lowercase hex, or ERR code then native main's 0. Missing
capability/file returns main -1/-2.

Independent acceptance:
```sh
python3 tools/genesis/qa/record_chain_oracle.py path/to/dur-next
```
Actual native output checked against Python hashlib over all cardinalities,
sequence near MAX, malicious pin/record/sequence mutations, swapped
records, rehashed altered history and malformed frames. A real sequential
16-step append replay uses each produced wire as input to the next,
checks old record bytes preserved and verifies each newly pinned head.
Separate native pure client and authority checks; no changes to input file.
