# ADR 0045: source ranges for ownership conflicts

A statically checked conflicting access (`DUR-O002`) reports the
conflicting access and the live loan that blocks it. For `check-json`
the existing stage, code, message and exit status stay unchanged. When
both ranges are available for the first reported error, the diagnostic
has two additional objects, `primary` and `related`. Each has `file`,
`start`, and `end`: a slash-separated project-relative source path and
zero-based half-open UTF-8 byte offsets. The actual error is at
`primary`; `related` points to the incompatible live loan. The ranges
do not assert which later statement made the loan live. Text `check`
shows the same two ranges in the error message.

An explicit borrow covers its operator and operand. A read highlights
the named access or full field path. For a write only the destination
is highlighted; the expression assigning its new value is not part
of that range. A borrowed call result retains the provenance of the
actual input loan used to source it. Name resolution, import-header
masking, CRLF, and inherited method materialization must not shift
offsets from their original file. Sources are not read again to locate
diagnostics, and spans are not reconstructed by searching for matching
source text.

Diagnostics without known paired locations retain the existing shape.
An aggregated diagnostic can still list several functions' failures,
but the locations, if present, refer to the first message only. This
change does not introduce locations for every compiler error, add
ownership rules, or widen the determinism and ABI profiles.

Use-after-move (DUR-O001) and use-before-initialization (DUR-O006) also
report a pair when both ranges are known: the failing access, and one
reachable move or uninitialized declaration responsible for it. At a join
the related location is a witness, not a list of all possible causes.
Origins are carried alongside existing dataflow facts, not added to the
visited-set key; the analysis budget and accepted programs do not change.
