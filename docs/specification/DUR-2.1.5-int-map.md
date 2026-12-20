# Partial ordinary host integer-map specification

### `DUR-IMAP-SNAPSHOT`

IntMap keys and values are exact signed 64-bit integers. Lookup returns
Option<int>; absence is distinct from a present zero. Setting or deleting
a key creates an immutable descendant without changing its ancestor.

### `DUR-IMAP-LIMITS`

A single map supports 1024 keys. A separate bounded retained-history pool
prevents an unbounded sequence of snapshot writes to even one key. Exceeding
either budget traps before recording the new version, with distinct errors.
This development witness set does not establish a general stable collection
or portability contract.
