# ADR 0114: checked element writes through a Copy record path

An indexed assignment may name a mutable local Copy record, a bounded
path of one or more declared record fields, and one final index into a
fixed int, bool or float64 array. The root must be a mutable owned Copy
record, not a reference, parameter or affine value. An index requires
int; the replacement has the exact scalar element type. Compound forms
require a numeric element. This does not add multidimensional writes,
intermediate indexing, type conversions or mutation through borrowed
roots. Existing standalone indexed assignments keep their behavior.

Evaluate the index expression once, trap on invalid bounds before
evaluating the RHS, and capture the old element once before the RHS for
a compound operation. Then run the RHS and existing checked arithmetic,
and update only that element. These steps do not add statement, loop-test
or entry ticks. Copies of the record remain independent. The loan
checker orders any compound read before the RHS and the actual write
after it against the complete named field path. Other fields do not
alias the target path.

The ordinary native verifier checks the nominal projected path, an
initialized mutable record root and the exact fixed array type. The
checked index operand is tied to the exact place, including the
distinction between a standalone local and a projected record field.
A compound read transitions its operand from checked to captured, and
compound stores must consume the captured operand for that same place.
A simple store instead consumes a checked but uncaptured operand. A
plain int is not a checked offset. The marker cannot be stored, returned
or passed to a call and cannot escape its statement. The two emitters
use the same safe bounds/load/store helpers; unsupported layouts and
over-budget supported functions still use checked AST emission.

The compile-time verifier charges the bounded name-path walk and
examined layouts. Element mutation writes in place, with no additional
record/array copy in the renderer's structural aggregate sum. Explicit
deterministic, C ABI, freestanding, VM and wire profiles are unchanged.
This is bounded IR coverage, not full stable evidence.
