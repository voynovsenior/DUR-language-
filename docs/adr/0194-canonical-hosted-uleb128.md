# ADR 0194: canonical unsigned 64-bit LEB128 byte representation

The ordinary hosted value library exposes `u64_to_uleb128(uint64) -> Bytes`
and `try_u64_from_uleb128(Bytes) -> Option<uint64>`. Groups hold seven
low-to-high value bits with bit seven denoting continuation. Zero is one
zero byte. The encoder emits the shortest representation. The decoder
validates a complete buffer, rejects trailing data, unterminated inputs,
extra zero groups, above-width bits, or lengths outside one to ten bytes,
without taking ownership or allocating a result handle.

This is generic unsigned data serialization, independent of host byte
order. It does not alter any VM, consensus or foreign interface format, and
does not add these hosted Bytes functions to the deterministic profile.
