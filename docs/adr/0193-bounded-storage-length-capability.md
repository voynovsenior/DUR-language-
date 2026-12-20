# ADR 0193: read-only size observation using the storage capability

`storage_len_with(StorageReadCap, string) -> IntResult` inspects the open
regular file selected by an already-issued read-only storage capability and
the existing validated single-component key. The operation reads no payload,
reveals no host path and allocates no Bytes handle. It observes size at that
instant; it is not a promise about a later read or concurrent update.

Regular-file, no-follow, link-count, and read-size policies are shared with
the payload reader. Missing or invalid keys use the same recoverable codes.
A length over the supported one MiB read limit returns LIMIT. Each metadata
request consumes one of the same 256 storage calls, including a failed key.
The compiler treats the operation as an external storage effect, not pure or
deterministic.
