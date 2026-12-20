# ADR 0195: bounded arguments for ordinary executables

Ordinary hosted programs can read arguments explicitly passed to the running
executable, excluding its own program name. `arg_count() -> Option<int>`
and `arg_text(int) -> Option<string>` expose one immutable view. Negative and
out-of-range indices return None. The entire view is unavailable if an
argument is not UTF-8, if there are more than 64 arguments, if one is larger
than 4096 UTF-8 bytes, or if their total exceeds 65536 UTF-8 bytes. The view
does not reorder, normalize or join arguments. An empty argument is different
from a missing argument.

The ordinary host populates the view lazily and keeps at most one Text handle
for each materialized argument. A later call with the same index does not
claim a second handle. Materializing a first handle charges the usual
Text/Bytes arena. These bounds describe the view, not shell or OS startup
limits. The two operations are external effects, forbidden in pure and in
deterministic programs. They do not read process environment, directories,
command history or arguments of any other process. No process spawning,
new C ABI surface, or command-line passthrough for `dur-next run` is added.
