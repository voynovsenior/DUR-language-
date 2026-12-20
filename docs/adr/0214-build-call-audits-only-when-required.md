# ADR 0214: build call audit tables only when they have a consumer

All source expressions, calls, arguments, dead branches and resolved
targets continue to undergo the ordinary type checker. The checker only
records the call-edge table when the complete linked program contains a
generic function or a purity promise. Generic cycle detection still sees
every edge, including those from an ordinary intermediary and resolved
static receiver edges. Generic instance identities and limits use their
existing separate table regardless of purity.

A purity promise means a declared pure function or a concrete
implementation of a pure static signature, including an inherited
default. If any promise exists, collect the same complete call-edge and
direct external-effect tables as before. Without a promise the effect
table has no reader and is not collected. This is a front-end bookkeeping
change, not effect inference or a purity or recursion semantic change.

When required, deduplicate targets within each caller. Attach that
caller's set once at the end of its checked body. Both consumers walk
sorted callers and sorted targets, the same lexical edge order as the
previous sorted tuple set. The recursive-component selection and
equal-length purity witness tie-breaking are unchanged. Repeating an
edge does not grow the table.
