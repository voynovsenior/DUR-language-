# DUR 2.1.5: portable UTF-8 text and signed decimal conversions

Partial rule inventory for the hosted native profile from
[ADR 0016](../adr/0016-text-scalars.md) and
[ADR 0068](../adr/0068-canonical-int64-decimal-text.md).
This does not freeze all library behavior, resource quotas, or VM profiles.
`string` is the source spelling of the runtime's `Text` value type.

### `DUR-TEXT-MEASURE`

`text_len(string) -> int` counts UTF-8 bytes.
`text_scalar_count(string) -> int` counts Unicode scalars, not grapheme
clusters, UTF-16 code units, or UTF-8 bytes. A combining accent contributes
one scalar of its own. Both counts are zero for an empty string. These
operations do not accept a `Bytes` value.

### `DUR-TEXT-INDEX`

`try_text_scalar_at(string, int) -> IntResult` uses zero-based scalar
indexes and returns the integer code point, with status zero on success.
It does not normalize or replace scalars. Negative indexes and indexes at or
beyond the scalar count give `INVALID_INPUT` (1) with the ordinary result
fallback, not a trap. Indexes are signed integers, not decimals or strings.

### `DUR-TEXT-SLICE`

`try_text_scalar_slice_utf8(string, int, int) -> BytesResult` uses the
half-open interval `[start, end)` in scalar coordinates and returns the
original UTF-8 bytes, with status zero on success. Empty slices, including
at the end, are valid. Negative, descending, or out-of-range intervals give
`INVALID_INPUT` (1) with the ordinary result fallback, not a trap.
A successful slice remains subject to shared runtime resource limits.

### `DUR-TEXT-TYPEDSCALAR`

[ADR 0216](../adr/0216-typed-scalar-text-access.md) defines
`try_text_char_at(string, int) -> Option<char>` and
`try_text_scalar_slice(string, int, int) -> Option<string>` using the
same scalar coordinates and half-open intervals. Invalid positions or
intervals return `None` with no arena allocation. Reading a scalar
does not allocate; a successful substring adds exactly one text value
with the same UTF-8 bytes under the existing resource limits. A valid
empty interval returns an empty string. Neither conversion normalizes
the input or changes the legacy numeric and byte result operations.
The hosted boundary cases retain one input and 4,095 successful empty
slices. A scalar read still succeeds at that point, but another successful
empty slice traps at the shared 4,096-handle limit.
The paired profile cases confirm that both calls are accepted by the
ordinary checker and rejected as hosted calls in the deterministic profile.

### `DUR-TEXT-UTF`

`bytes_from_utf8(string) -> Bytes` copies the original UTF-8 bytes;
`bytes_to_utf8(Bytes) -> string` accepts valid UTF-8 only. Invalid bytes
cause a runtime failure, not a replacement character or a recoverable
result; evaluation stops at the failure. Neither conversion normalizes
text. `text_eq(string, string) -> bool` compares exact text, so composed
and decomposed spellings need not compare equal.

### `DUR-TEXT-VALIDATE`

[ADR 0127](../adr/0127-utf8-byte-validation.md) defines
`bytes_is_utf8(Bytes) -> bool`: check the entire original payload in a
single pass, without replacing bytes, allocating an arena handle, or trapping
on malformed text. A valid input may be empty or contain NUL, BOM, or
noncharacters; a surrogate, an incomplete sequence, an overlong sequence,
or a value above U+10FFFF fails. A `string` argument is a type error.

### `DUR-TEXT-DECODE`

`try_bytes_to_utf8(Bytes) -> Option<string>` decodes valid UTF-8 without
replacing or normalizing bytes. Empty and NUL-containing sequences are valid.
Malformed UTF-8 produces `None` with no new arena entry. A successful
conversion adds one text value subject to the existing arena limits.
The strict conversion still traps on malformed UTF-8.

### `DUR-TEXT-CODEPOINT`

`try_code_point_to_text(int) -> Option<string>` converts one Unicode scalar
value (including noncharacters) without normalization. Negative values,
surrogate code points and values above U+10FFFF return `None` before
allocating an arena entry. Both recoverable conversions are specified by
[ADR 0202](../adr/0202-recoverable-unicode-codecs.md). At the shared
handle limit, malformed bytes and invalid code points still return
`None`; a valid conversion instead reaches the ordinary arena trap.

### `DUR-TEXT-ESCAPE`

A hosted native string literal supports `\u{H}`, with one through six
ASCII hexadecimal digits between braces, upper or lower case. The value
must be one Unicode scalar (0 through U+10FFFF, excluding surrogates).
The lexer rejects empty, overlong, incomplete or malformed escapes and
reports the offending source **byte**. An escape does not normalize or
replace other characters. Escaped NUL, quote or backslash is data and
does not terminate the token or cause a second round of escapes.
This is the string form defined by [ADR 0130](../adr/0130-string-unicode-escapes.md);
a separate character literal type is not enabled by this rule.

### `DUR-TEXT-BYTES`

`try_bytes_get(Bytes, int) -> IntResult` returns the unsigned value
0..255 at a zero-based **byte** index. `try_bytes_slice(Bytes, int, int)
-> BytesResult` returns the original bytes in the half-open interval
[start, end). Empty intervals, including at the end, are valid. Negative,
descending and out-of-range coordinates return `INVALID_INPUT` (1)
without allocating a value or trapping on the invalid coordinate.
A successful slice remains subject to shared value and arena limits.
Both operations work independently of whether the buffer is valid UTF-8.
Existing strict byte operations are unchanged.

### `DUR-TEXT-FORMAT`

`int_to_decimal_text(int) -> string` takes one signed 64-bit integer and
emits its shortest ASCII decimal spelling, using one ASCII hyphen-minus
only for negative values. Zero is exactly `"0"`. Neither locale, grouping,
decimal points nor a leading plus sign change the result. The formatted
string is valid input to the inverse parser.

### `DUR-TEXT-PARSE`

`try_decimal_text_to_int(string) -> IntResult` accepts exactly `0` or
`-?[1-9][0-9]{0,18}` in ASCII and only values within signed 64-bit range.
On success it returns the exact value and status zero. On malformed or
out-of-range input it returns `INVALID_INPUT` (1) with the ordinary
fallback, without trapping. This includes signs without digits, negative
zero, leading zeroes, whitespace, ambiguous Unicode characters, embedded
NUL, fractional or exponent forms, and any extra bytes. The source integer
literal grammar is separate from this text parser.

### `DUR-TEXT-UNSIGNEDDECIMAL`

`uint64_to_decimal_text(uint64) -> string` emits the shortest ASCII decimal
spelling without a sign. `try_decimal_text_to_uint64(string) -> Option<uint64>`
accepts exactly `0` or `[1-9][0-9]{0,19}` in ASCII, and rejects overflow,
signs, alternate bases, leading zeroes, and whitespace. The full uint64
range is available without an intervening signed conversion.

### `DUR-TEXT-WIDEDECIMAL`

[ADR 0218](../adr/0218-canonical-wide-integer-decimal-text.md) defines
canonical decimal conversions for `int128`, `uint128` and `uint256`.
The corresponding `*_to_decimal_text` formatter accepts only its exact
scalar type and returns its shortest ASCII decimal string. Each
`try_decimal_text_to_*` parser takes a string and returns an
`Option` of the exact target integer. Only nonzero signed inputs may
use an ASCII minus; all forms reject leading zeroes, plus signs,
whitespace, alternate spellings and values outside the target range.
Successful and failed parses do not allocate another arena value.
A successful formatter uses one ordinary text value.
To compare parsing and formatting independently against Python integers,
run `python3 tools/release/wide_decimal_oracle215.py --compiler /path/to/dur-next`.
The oracle also checks noncanonical spellings and exact signed limits.

### `DUR-TEXT-PATH`

Portable relative path strings use 1–8 slash-separated storage-key
components, at most 256 bytes total. Valid text is not normalized or
checked against the host filesystem. Join, parent and leaf return exact
strings or `None` if invalid; a valid single component has no parent.
See [ADR 0206](../adr/0206-portable-relative-path-text.md).
The existing storage capability still accepts only one flat key.

These value operations can be used in a `pure` function. They use the
hosted value runtime, not a filesystem, network or platform text service.
Some fixtures use console output outside pure code solely to observe exact
bytes; this is not a statement that console output is pure.

Run `python3 tools/release/native_draft215.py --tranche portable-text --batch-host --compiler /path/to/dur-next`.
The development runner uses the same fixture schema as stable verification.
It checks exact acceptance and rejection without a compiler toolchain in
PATH, verifies hosted lowering, and builds and executes actual hosted
binaries offline using the locked dependencies. It cannot authorize release.

The draft inventory keeps the hosted source fixtures adjacent so a batch can
reuse only its private pinned Cargo dependency build. Each executable still
runs independently from its own fixture directory with exact output and
exit assertions. Package fixtures retain their own ordinary entry checks.
