# ADR 0216: typed recoverable scalar text access

The ordinary hosted library adds `try_text_char_at(string, int) ->
Option<char>` and `try_text_scalar_slice(string, int, int) ->
Option<string>`. Positions count Unicode scalars, starting at zero.
Substrings use the half-open interval `[start, end)`. Empty intervals
are valid, including at the end of empty and nonempty text. Negative,
descending and out-of-range coordinates return `None` without allocating
an arena entry. A scalar result is a plain `char` and uses no arena slot.

A successful substring creates one ordinary text value containing the
same UTF-8 bytes, under existing value size and arena limits. There is
no NFC/NFD normalization, replacement, grapheme or UTF-16 indexing.
Both calls are pure ordinary-host value operations, without new
authority. The legacy numeric-code-point accessor and UTF-8 byte-slice
result keep their existing interface, behavior and limit accounting.
All variants share the same scalar lookup and interval boundaries.
The deterministic and native C ABI subsets do not change.
