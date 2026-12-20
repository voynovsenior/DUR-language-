# ADR 0229: bounded raw byte search and comparisons

Ordinary hosted programs can compare immutable Bytes or search within
them without conversion to Text or creating another arena value.
`bytes_find` returns the earliest byte offset, not a Unicode index;
an empty pattern matches at zero and a missing pattern returns None.

Comparison helpers and search share a separate 32 MiB logical work
allowance per execution thread. Each call charges the sum of input
lengths, with a minimum charge of one, even if it can return immediately.
The text work meter is unchanged. Byte search has linear work in the
input lengths and uses at most 4 MiB of temporary prefix-table storage.
Blob size and arena limits remain unchanged.

These are ordinary byte utilities, not constant-time secret comparisons.
They need no new host capability and are not admitted to deterministic
source or direct C/portable ABI profiles.
