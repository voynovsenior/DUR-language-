# Ordinary typed vector prefixes (draft)

### `DUR-VECPREFIX-TYPE`

`vector_truncate(Vec<T>, int) -> Option<Vec<T>>` preserves the exact element
type and takes no ownership of its input. There is no implicit width
conversion of the supplied length and no admission in the deterministic
or C ABI profiles.

### `DUR-VECPREFIX-PERSIST`

A valid prefix has exactly its specified length and unchanged elements
at retained positions. Negative or oversized lengths return None without
allocating. A prefix cannot expose truncated elements, and a later push
writes before making the new position visible. All older versions remain
unchanged. A distinct nonempty prefix consumes one existing history record,
not a new copy of the value. Walking a prefix record uses the ordinary
bounded typed history allowance.
