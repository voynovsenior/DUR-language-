# ADR 0196: recoverable ordinary JSON value input

`try_json_decode(string) -> Option<Json>` uses the existing bounded
JSON grammar, including duplicate-key rejection after escape decoding.
It returns None for malformed, too deeply nested, trailing, or individually
oversized JSON, and does not retain an arena value on failure.
`try_json_get_int(Json,string) -> Option<int>` and
`try_json_get_text(Json,string) -> Option<string>` require an object with
the named field of exactly the requested kind. An absent key, an
out-of-range integer, a decimal number, and an incompatible value yield
None rather than performing implicit conversion. JSON null is a value,
not a missing input document.

The recoverable parser additionally charges the actual input bytes,
with a minimum of one, on every call against a 16 MiB per-run budget.
Overall budget exhaustion and a full immutable arena still trap; input
errors do not. This makes repeated failed parsing bounded. These APIs
remain ordinary hosted operations; they are not added to the
deterministic or foreign ABI profiles. The existing trapping functions
and serialization format remain unchanged.
