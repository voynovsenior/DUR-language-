# ADR 0033: Canonical transfer ledger v1

Profile ID: `dur-ledger-transfer-v1`. This is a deterministic reference
profile for local replay of a batch of already-authorized transfers. It
does not authenticate transactions, execute DUR2 programs, run chain
consensus, commit a state root, add networking, or provide a production
database or crash-recovery protocol.

## State and batch bytes

All integer fields are unsigned little-endian. `u32` is exactly four bytes
and `u64` is exactly eight. Different magic, malformed lengths, a
count above the limit, padding, and trailing data are errors.

| File | Four-byte ASCII magic | Next field | Records in exactly this order |
|---|---|---|---|
| State | `DLS1` | `u32` count, 0 to 4096 | `(id, balance, next_nonce)`, 3 x `u64` |
| Batch | `DLT1` | `u32` count, 0 to 4096 | `(from, to, nonce, amount)`, 4 x `u64` |

A state has strictly increasing nonzero account IDs. A batch has nonzero
sender and recipient IDs and is strictly increasing by unsigned
`(from, nonce)`: nonce uniqueness is per sender, not global. Neither
decoder sorts, merges or repairs input. Both formats permit an empty list.
State encoding always emits the existing account order.

## Transition and rollback

Validate both files in full before applying any transfer. Apply them in
wire order to an isolated in-memory snapshot. For each transfer, perform
the following checks in order and stop on the first failure:

1. Sender and recipient differ, and amount is nonzero.
2. The sender exists, then the recipient exists. This profile does not
   create accounts.
3. The transfer nonce equals the current sender's `next_nonce`.
4. The sender has enough funds, the recipient's balance can increase
   without overflowing `u64`, and the sender's nonce can increase by one
   without overflowing `u64`.

On success, subtract the amount from the sender, add it to the recipient,
and increment the sender's nonce. The recipient's nonce does not change.
Commit only when every transfer succeeds. On any failure the original
in-memory state and its canonical bytes are unchanged. Replay depends
only on the two wire inputs; no clocks, floating-point, OS state, or
platform byte order enter the transition.

## CLI and diagnostics

```sh
cargo build --locked --bin dur
target/debug/dur ledger-replay input.dls transactions.dlt output.dls
```

The inputs are explicit regular files. The command writes a *new* output
file and prints `OK` when successful. It stages the full bytes in the
destination directory and publishes with a no-replace hard link, so a
transition error never creates the destination and an existing file is
not overwritten. Use a stable working directory and a filesystem with
same-directory hard-link support. The file's metadata and OS errors are
outside the replay format. This is atomic publication, not a power-loss
durability guarantee.

Profile errors exit nonzero and report `DUR: ledger error N` followed by
` tx=I` only for transition errors, where `I` is the zero-based transfer
index. Codes are stable within this profile:

| Code | Meaning |
|---:|---|
| 1 | Invalid state header, count, or length |
| 2 | Invalid batch header, count, or length |
| 3 | Noncanonical account IDs |
| 4 | Noncanonical sender/recipient IDs or transfer ordering |
| 5 | Unknown sender |
| 6 | Unknown recipient |
| 7 | Sender nonce mismatch |
| 8 | Insufficient funds |
| 9 | Recipient balance overflow |
| 10 | Sender nonce overflow |
| 11 | Self-transfer or zero amount |
