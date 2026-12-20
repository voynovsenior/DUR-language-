# ADR 0172: thread-local immutable ordinary IntMap

IntMap maps signed 64-bit keys to signed 64-bit values. The ordinary host
library exposes int_map_new, int_map_len, int_map_get, int_map_set, and
int_map_remove. Reads return Option<int>. Updating returns a new snapshot,
while old handles stay valid. No-op changes allocate nothing.

A 64-level bit trie has no hashing, collisions or recursion. An update
reuses off-path nodes and allocates at most 65 fixed-size nodes. A snapshot
holds at most 1024 keys. The thread-local arena caps retained node counts
and payload bytes and checks quotas before recording new nodes. This
tranche is not an iterator, persistent store, shared mutable map, or
deterministic VM data type.
