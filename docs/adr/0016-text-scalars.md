# ADR 0016: explicit Unicode-scalar operations on UTF-8 text

Status: 2.1.4-dev standard-library extension. This does not change the
language's source encoding or existing byte-oriented functions. The runtime
type `Text` is written `string` in DUR source.

* `text_len(Text) -> int` still counts UTF-8 bytes.
* `text_scalar_count(Text) -> int` counts Unicode scalars, not grapheme
  clusters (user-perceived characters).
* `try_text_scalar_at(Text, int) -> IntResult` returns the scalar's integer
  code point at a zero-based index. It does not normalize or case-fold.
* `try_text_scalar_slice_utf8(Text, int, int) -> BytesResult` returns the
  original UTF-8 bytes at scalar boundaries `[start, end)`. Empty slices
  are valid, including at the end. On success the bytes can be used directly
  or decoded with `bytes_to_utf8`.

Negative indexes, backwards ranges, and bounds past the end report
`INVALID_INPUT` (1) with the existing result APIs. Indexing the end itself
is invalid; ending a slice there is valid. No invalid-range operation
allocates a result payload. The work scans at most one existing 1 MiB UTF-8
value, and a successful slice copies at most that many bytes into the normal
bounded arena. Shared runtime memory/handle exhaustion still traps, as for
the other successful byte-producing operations.

See `examples/text_scalars.dur` for a native example including a multibyte
emoji and a combining accent.
