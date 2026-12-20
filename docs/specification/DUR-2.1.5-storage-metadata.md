# Ordinary read-only storage metadata (draft)

### `DUR-STORAGEMETA-LENGTH`

`storage_len_with(StorageReadCap, string) -> IntResult` accepts only an
existing read capability and a valid key. A successful response is the
current byte size of a regular admitted file within the one MiB read cap.
A missing key, invalid key, disallowed file type, or oversized file has
the same recoverable code family as a normal storage read. This command
does not read the file payload, enumerate the host filesystem or create a
file. It consumes one of the shared 256 storage requests even on failure,
and remains an external effect for purity and deterministic checking.
