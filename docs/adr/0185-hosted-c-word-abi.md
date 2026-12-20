# ADR 0185: separate hosted C word ABI for uint64

The existing scalar, record, provider and freestanding ABIs keep their exact
signatures and result fields. The new hosted `build-c-word` exports a closed,
acyclic scalar-only `int`, `uint64`, and `bool` profile under its own
`dur_word_abi_v1` symbols, header and manifest. Arguments use int64_t,
uint64_t and checked 0/1 uint8_t respectively. Result storage is a 16-byte
C-layout pair: uint64_t value followed by int64_t status. Success storage is
an unsigned value, exact signed two's-complement bits, or 0/1 as stated for
each symbol in the manifest. The signed decoder in the header does not rely
on an out-of-range unsigned-to-signed C conversion.

Status codes, bounded source graph and fuel, checked arithmetic, and
sandbox-free scalar behavior retain their existing contract. An ABI call
never accepts an arbitrary pointer. Failure zeroes the value field. There is
no change to provider objects, deterministic admission, freestanding code,
wire formats, or cryptography. Imported plain modules are subject to the same
front-end and closed graph rules as the existing hosted scalar ABI.

## Build and run the example

On native Linux x64 and macOS with a system C compiler:

```sh
dur-next build-c-word examples/c_word_abi215/words.dur demo word-lib
cc -std=c11 -Iword-lib examples/c_word_abi215/harness.c \
  word-lib/libdur_word_abi_v1_demo.a @word-lib/dur_word_abi_v1_demo.link.rsp \
  -o word-example
./word-example
```

On Windows use the x64 MSVC developer prompt and `/MD`. The output is
`dur_word_abi_v1_demo.lib` rather than a GNU archive. Link the matching
generated response file. All builds require the pinned Rust toolchain.
