# ADR 0212: floating-point token syntax is checked before target-width rounding

Ordinary decimal floating tokens use the same spelling rules whether a
later context selects binary32 or binary64. A leading ASCII digit is
required; at least one of a nonempty fractional part or an exponent
must be present. The exponent accepts either case of E, an optional
sign, and one or more decimal digits. The sign of the value is outside
the token. Numeric separators, suffixes and nondecimal float prefixes
are not admitted. Trivia cannot split a token.

The lexer rejects a value outside its finite binary64 conversion
range; a binary32 context rounds the original decimal spelling
directly to binary32 and rejects its own nonfinite result. Diagnostics
for grammar violations such as separators must not imply the literal
was already assigned a binary64 type. Contextual conversion, normal
arithmetic overflow and separate deterministic profiles are unchanged.
