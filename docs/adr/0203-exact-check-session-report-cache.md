# ADR 0203: reuse the last exact local check report

The ordinary in-memory check session may return its preceding JSON result
without linking or checking semantics again. Before any reuse it still
opens and validates all reachable paths, reads every source subject to
ordinary quotas, parses each module header, and loads and authorizes the
current import graph. The fast path requires the same canonical project
root, exact raw UTF-8 bytes for every file, identical visit order and relative
file names, the same parsed import policy, and a previous completed load.
No mtimes, hashes or approximate equivalence are used. A changed byte or
dependency, a graph change or a failed load causes a fresh check and cannot
reuse the previous result. Successful loads with a semantic rejection are
eligible, including exact diagnostic ranges. Loader failures themselves are
not cached.

Unlinked trees stay in the syntax cache until a fresh link actually needs
them. An unchanged session validates source paths and revisions without
cloning their cached trees. Fresh checks still link modules in dependency
order, and parser failures retain precedence over errors in later imports.

This reuses a single previous report in each session. The source cache
still holds at most 64 unlinked syntax entries and 1 MiB of source bytes.
Its hit/miss counters and the version 1 JSON wire shape are unchanged.
There is no disk cache, parallel compiler, cross-process reuse or change to
fresh checking, building or the deterministic profile.
