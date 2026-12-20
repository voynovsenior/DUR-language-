# ADR 0221: cache exact project overlay requests in a checker session

A development compiler advertising `check_project_overlay_session: 1`
also understands `overlay <size>\n` in the existing `check-session`
transport. The canonical decimal size is the number of immediately
following bytes of one complete project overlay frame (ADR 0220).
The old `check\n` and `check\r\n` requests, reply schema, 4,096
request limit and EOF behavior stay unchanged.

A framed request has the same result as a fresh project overlay check.
The session still validates reachable paths, imports, file quotas and
exact bytes. It can reuse unlinked syntax and, on exact unchanged
snapshots, the last checked report just as for saved files. A bad inner
frame gives a load diagnostic, consumes its announced bytes and discards
the previous cache. An invalid outer length or a truncated body is a
transport failure. The frame length cannot exceed its existing aggregate
body and header budgets. No source, manifest or disk cache is written.

When the compiler advertises this interface the editor sends project
buffers through its persistent checker. Older compilers keep the one-shot
project overlay path or the legacy single-entry fallback.
