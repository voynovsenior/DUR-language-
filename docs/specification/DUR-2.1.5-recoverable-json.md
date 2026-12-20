# Ordinary recoverable JSON (draft)

### `DUR-JSON-INPUT`

`try_json_decode(string)` returns a valid hosted Json handle or None.
The grammar requires one complete JSON value with no trailing value
and unique decoded object keys. Malformed input, duplicate decoded keys,
excessive nesting and per-document size exhaustion return None without
allocating an arena handle. The separate cumulative parser-effort and
global arena limits still trap. This operation does not accept Bytes
implicitly and is not admitted in the deterministic profile.

### `DUR-JSON-FIELDS`

`try_json_get_int(Json,string)` and `try_json_get_text(Json,string)`
perform an exact object-field lookup and return None for an absent key,
non-object value or mismatched kind. Integer results must be exactly
representable as int64; decimals are not converted. Strings are returned
unchanged, with no case folding or Unicode normalization. A field lookup
does not modify the source object.
