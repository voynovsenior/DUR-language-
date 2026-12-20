# ADR 0174: smaller numeric widths in ordinary word vectors

Ordinary immutable Vec instances accept signed and unsigned 8-, 16- and
32-bit integers and finite binary32 in the same fixed word arena as the
existing supported scalar types. Exact element type and alias canonicality
remain requirements; there are no mixed-width implicit conversions.
Binary32 encoding preserves the bits of every finite value including
signed zero and subnormals. Vector history, limit and older-snapshot
semantics are unchanged. Values wider than one word, host references
and deterministic execution are not admitted by this change.
