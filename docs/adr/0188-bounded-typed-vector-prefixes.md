# ADR 0188: immutable prefixes of typed vectors

`vector_truncate(v, length) -> Option<Vec<T>>` returns the immutable prefix
of the existing typed vector. Length must be an int between zero and the
current length inclusive. Invalid lengths return None without allocating.
The same length reuses the old handle; a zero prefix reuses the empty
handle. Other successful prefixes retain one bounded history record and
do not copy the elements. Older branches remain unchanged.

A prefix marker contains no element. A later push writes its position
before the extended length can be observed, so truncated values never
reappear unless explicitly written. Marker traversals count against the
same typed history walk budget. The existing per-value length and per-thread
version ceilings still apply. The operation has no ambient effect and does
not admit vectors to C ABI, freestanding, or deterministic profiles.
