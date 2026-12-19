# ADR 0065: owned byte leaves in nested local records

Status: bounded extension of ADRs 0043, 0054 and 0057 in the ordinary native
development profile. The existing record depth (8), direct field (32), and
transitive cell (256) limits also apply to affine records.

A record is affine if it directly or transitively contains an `own Bytes`
field. A local affine record literal initializes every field, including
explicit nested literals for affine children. Affine children are not
independent expression values; only a whole named root may be transferred
to another local under ADR 0057. No implicit copy, whole-child assignment,
or affine parameter, return, enum payload or foreign ABI is admitted.

`move record.child.payload`, `ref record.child.payload`,
`mut ref record.child.payload`, and `record.child.payload = value;`
operate on a named `own Bytes` leaf (up to 8 member names). The last two
require a mutable root. The assignment evaluates its right-hand side first.
Branches may establish or restore a leaf only where the existing
definite-initialization rules prove it; a whole transfer requires all
leaves initialized. A field assignment cannot revive a consumed root.
Place overlap is prefix-based and never affects disjoint siblings.
Passing a leaf loan through a source-bound relay cannot extend its owner
beyond the lexical binding. No indexed place or temporary base is added.

The emitter uses safe Rust field paths and marks all transitively affine
records non-Copy. Only initialized owned field wrappers are dropped under
the same scope-exit rules as ADR 0054; no destructor, arena erasure,
arbitrary lifetime inference or new calling convention is introduced.
