# Experimental bounded Merkle SDK

The pure DUR module in `examples/genesis/merkle_sdk/merkle_sdk.dur` uses existing SHA-256 primitives; it accepts 1–16 ordered 32-byte commitments. This is a fixed 16-leaf tree, not an arbitrary-size tree. All concatenations are raw bytes, integers are signed little-endian i64. Domain strings are ASCII, without termination.

- Occupied leaf: SHA256(`DUR-MERKLE-LEAF-V1` || count || index || commitment32).
- Empty leaf: SHA256(`DUR-MERKLE-PAD-V1` || count || index).
- Parent: SHA256(`DUR-MERKLE-NODE-V1` || left32 || right32).
- Root: exactly four pairwise reductions, adjacent ordered nodes.
- Inclusion proof: four 32-byte sibling hashes, bottom-up, exactly 128 bytes. Count and zero-based index are explicit external inputs; left/right determined from each index bit. Wholly padded sibling subtrees must match canonical padding hashes; partially occupied sibling subtrees are represented by their hashes, not independently expanded. Verification compares the reconstructed root to a separately trusted pin.

Errors: 90 count outside [1,16]; 91 length mismatch; 92 index outside the permitted range; 93 malformed demo frame. False indicates a valid-length but nonmatching proof. `prove` checks index before count, `verify` count before index. No automatic salt, authenticity, secrecy, membership privacy, constant-time comparison, consensus, network or persistence claims. A caller must separately authenticate and retain the expected root; never accept an untrusted attacker-supplied root as authority. Changing count or position changes the encoded leaf. This module alone is not a complete blockchain.

Native demo accepts `merkle.dmf` read-only under explicit storage capability. Wire `DMF1`, mode byte, count i64, index i64, then mode 1/2 concatenated commitments or mode 3 commitment32 + proof128 + expected32. Mode 1 index must be 0. Outputs ROOT/PROOF lowercase hex, MATCH/MISMATCH, or ERR code; missing capability/file -1/-2. Independent standard-library Python oracle covers every valid count and position, duplicate commitments, ordering, malformed framing, and changed proof inputs.

```sh
python3 tools/genesis/qa/merkle_oracle.py path/to/dur-next
```
