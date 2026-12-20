# ADR 0181: portable fixed-width hosted integer codecs

The ordinary host library provides fixed-width signed and unsigned 64-bit
integer encoders in little- and big-endian byte order. Encoders allocate
exactly eight payload bytes in the existing bounded immutable value arena.
Signed encodings use the 64-bit two's-complement representation. Decoders
test for exactly eight bytes and never copy an oversized byte buffer.
Checked signed decoders return the existing `IntResult` invalid-input code
for any wrong width; checked unsigned decoders return `None` with no truncated
or partial value. Success does not depend on host endianness or word size.
No ambient authority or extra allocation is required to decode. This is
ordinary data serialization, not a VM, wire-consensus or cryptographic API.
