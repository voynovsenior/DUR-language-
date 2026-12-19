# ADR 0167: verified ordinary native flat tuples

The ordinary typed control-flow graph admits nonempty flat structural tuples
of at most eight IR scalar atoms. Type comparison checks each positional
member, not merely arity. Tuple construction consumes the ordered input
segment; the verifier independently reconstructs its shape and checks every
static numeric projection against it. Tuple values participate in the ordinary
aggregate cell budget for locals, stack joins, construction, copies and call
results. Minimum and maximum arity, missing elements, aggregate members and
invalid projection offsets are rejected at the IR boundary.

The Rust renderer preserves operand evaluation order and uses unambiguous
singleton tuple syntax. Nested tuples, aggregate member types and the full
ordinary type universe are not newly admitted by this IR decision. Existing
type-checked ordinary fallback for unsupported shapes is unchanged.
Deterministic IR, freestanding and C ABI admission do not change.
