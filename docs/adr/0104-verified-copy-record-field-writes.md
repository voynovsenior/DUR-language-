# ADR 0104: projected writes to ordinary Copy records

A mutable local Copy record now accepts a named field path as an assignment
target. Simple assignment replaces a scalar leaf or a declared Copy record
subtree of exactly the same nominal type. ADR 0109 extends whole-field
replacement to fixed scalar arrays. Compound assignment supports
numeric int and float64 leaves, with the same checked operations as
ordinary assignment. Paths are limited to eight named direct projections;
indirection, element syntax inside the path and implicit conversions
are not added. The existing affine projected replacement rules stay
unchanged and still do not accept compound assignment.

Evaluate the RHS once, then store a simple assignment. For a compound
operation, copy the old numeric field value once before evaluating the
RHS; then perform the existing checked operation and update the field
only on success. A write affects the designated lexical value, not any
previous by-value copy. No Rust borrow is held across RHS evaluation.
The ordinary borrow analysis checks the old access before the RHS and
the write after it, including already live loans.

For scalar-only Copy layouts, native IR resolves the full nominal path
from an initialized mutable local. It independently checks that the
root is not a parameter, each member belongs to its declared layout,
and the value has the exact leaf/subtree type. A compound capture carries
an internal marker for that exact slot and path, through any short-circuit
branches in the RHS. It can only be consumed by the matching write, never
stored in a source local, passed to a call, returned or held across a
statement boundary. The representation needs no runtime index token or
runtime bounds check for named fields. Unsupported layouts and the
existing over-budget functions retain the checked AST backend.

Verifier work charges bounded path length and examined fields; the
renderer writes the field in place without materializing another record.
The existing aggregate cap accounts for subtree values from the RHS.
Runtime tick/trap order is unchanged. The deterministic profile,
C ABI, freestanding, VM and wire formats are unchanged. This bounded
expansion does not certify the full IR or a stable release.
