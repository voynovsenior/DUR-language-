# Ordinary process argument view (draft)

### `DUR-ARGV-INPUT`

`arg_count()` and `arg_text(index)` access the same ordered immutable
argument view, without the program-name entry. Both are ordinary host
effects and cannot appear in pure code. Argument indexing requires int;
negative or missing positions return None rather than trapping.
An omitted argument is not an empty argument.

Invalid UTF-8, more than 64 arguments, more than 4096 bytes in one
argument or more than 65536 total bytes rejects the whole view. There is
no implicit conversion, normalization, other process access, or access
to ambient paths. The view and its text handles are independent of
runtime storage/network authority. A first successful materialization
uses the general text arena; repeated lookup reuses the same handle.
After the shared 4,096-handle limit is reached, an already materialized
argument and invalid indexes still do not allocate. The first lookup
of another valid index, even an empty argument, traps with the ordinary
arena-limit diagnostic. The native integration test checks both paths
with the same compiled program and different argument counts.
