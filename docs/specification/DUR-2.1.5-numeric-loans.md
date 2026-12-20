# Ordinary numeric reference types

This is a partial executable development specification. It does not specify
full general region inference, concurrency, foreign C references, traits
with borrowed numeric receivers, or deterministic execution.

### `DUR-NUMREF-EXACT`

The type of a shared or exclusive scalar reference includes its exact
referent width and signedness. The byte and uint8 aliases are identical;
references to unrelated widths or signedness do not convert implicitly.

### `DUR-NUMREF-ORIGIN`

A returned scalar reference must name the borrowed source parameter or an
admitted projection in its origin contract. Shared references remain subject
to exclusive access conflict checks. Numeric representation does not change
origin, mutability, or aliasing requirements.
