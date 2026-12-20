# Ordinary fixed integer byte codecs (partial)

### `DUR-INTBYTES-WIDTH`

Ordinary encoders convert an exact int or uint64 value into eight bytes.
Signed decoders interpret the high bit as a two's-complement sign. Unsigned
decoders keep the full range including values beyond int's positive range.
Arguments of the other signedness are not coerced.

### `DUR-INTBYTES-ORDER`

`i64_to_be`, `u64_to_be` and their matching decoders use the first byte as
the most significant byte. The suffix `_le` instead means least significant
byte first. Encoder results are identical across native targets and do not
depend on host word size or use of aligned storage.

### `DUR-INTBYTES-ERROR`

A decoder reads exactly eight bytes and examines the length before copying
those bytes. On another length, checked signed decoders return the existing
invalid-input result code 1, checked unsigned decoders return `None`, and
the explicit trapping signed decoders trap without producing a value.
Encoding and decoding require no console, network, or filesystem authority.
These operations belong to the ordinary hosted library, not the
deterministic VM or a consensus protocol.

To verify the tracked draft cases on a local compiler, run
`python3 tools/release/native_draft215.py --tranche fixed-integer-bytes --batch-host --compiler /path/to/dur-next`.
The development-only batch shares private build dependencies for consecutive
source fixtures. Each executable still runs in its own case directory with
exact output, exit and checked-error expectations.

The separate independent comparison
`python3 tools/release/fixed_integer_bytes_oracle215.py --compiler /path/to/dur-next`
uses Python's integer byte-order semantics for fixed and seeded words,
and checks recovery and trapping on other lengths. An asymmetric word
is checked in both orders as decoder input, not just round-tripped
through two potentially matching implementations. These are development
observations, not a normative coverage or portability certification.
