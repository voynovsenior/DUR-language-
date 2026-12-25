# CIB6: bounded typed helper invocation
An acyclic three-file source bundle. The caller source.dur is exactly a pure
int/bool main with up to 4 typed immutable parameters and a terminal call to
left(...) or right(...), using direct caller parameter names as arguments.
Both left.dur and right.dur are independent verified CIB5 pure main functions
(the file name is the external helper alias); no helper-to-helper calls,
recursion, arbitrary caller expressions, or link-time code loading.
Argument maps permit reordering, duplication, or unused caller parameters.
CIB6 wire contains magic, caller arity byte, caller parameter type tags,
return tag, target byte (0 left/1 right), argument count and slot-map bytes,
then two length-prefixed CIB5 blobs (unsigned 16-bit little-endian lengths).
Both helpers are validated before execution; the selected helper is checked
for exact return type, arity and argument types. Strict CIA6 invocation accepts
canonical caller values, then forwards the mapped bytes as a CIA5 invocation
and calls the selected DUR-written CIB5 VM; the resulting trap index is callee
local. This is a bounded typed link/call experiment, not general function
calls nor full compiler self-hosting. CIB1–5 remain unchanged. No writes or
network access; source and wire adapters use fixed scoped input files.
