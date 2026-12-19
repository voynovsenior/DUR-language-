# ADR 0068: canonical signed decimal text conversion

Status: bounded standard-library increment for the general native DUR profile.

- `string int_to_decimal_text(int value)` emits the shortest ASCII decimal
  representation, with a single ASCII hyphen-minus on negative values. Zero
  emits exactly `"0"`. No grouping, decimal point, or locale is used.
- `IntResult try_decimal_text_to_int(string text)` accepts exactly
  `"0"` or `-?[1-9][0-9]{0,18}`, and then only values in
  `[-9223372036854775808, 9223372036854775807]`. On success the result carries
  the exact integer and status 0. Every malformed or out-of-range input
  returns `INVALID_INPUT` (1) without trapping. This includes leading zeroes,
  negative zero, a plus sign, whitespace, embedded NUL, Unicode digits,
  exponent forms, and any trailing text.
- Parsing borrows the existing string, rejects overlong values before scanning
  them, examines at most 20 bytes, and never allocates a new arena value.
  Formatting allocates one ordinary string of at most 20 bytes subject to
  the existing arena limit. Existing integer and binary codecs are unchanged.
- The two functions are inverses on signed 64-bit values and on accepted
  strings. They are pure value operations and require no host capability.
  They do not add text to the restricted scalar deterministic or bytecode
  profiles, nor do they define a JSON canonicalization scheme.

```c
int main() {
    IntResult value = try_decimal_text_to_int("-42");
    if (text_eq(int_to_decimal_text(int_result_or(value, 0)), "-42")) {
        return 42;
    }
    return -1;
}
```
