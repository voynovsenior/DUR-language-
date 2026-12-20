# ADR 0222: locate binding and range-bound type mismatches

When an otherwise typed initializer has the wrong type for its annotated
binding, the ordinary type checker highlights the written initializer,
excluding adjacent trivia and its semicolon. For lowered integer range
loops, it locates the actual written start or end expression separately.
An error already reported inside the expression, such as an unknown
local name, retains its narrower location. The human-readable message,
stage, and code do not change.

Ranges are half-open byte offsets in the original UTF-8 snapshot, including
an imported file's current overlay if supplied. This applies to project
checks and repeat checks alike. The synthesized loop binding has no
fabricated initializer position. No admitted program, loop semantics,
error precedence, or required stable release gate changes.
