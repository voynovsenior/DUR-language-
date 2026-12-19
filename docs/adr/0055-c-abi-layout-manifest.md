# ADR 0055: versioned hosted C ABI layout descriptor

`dur-next build-c` now writes `dur_abi_v1_NAMESPACE.abi.json` alongside the
native archive, header, and response file. This is additive: the header,
symbols, response file, and meaning of return statuses remain those of
[ADR 0015](0015-scalar-c-abi-v1.md). `build-freestanding` keeps its
existing object-and-header outputs.

- `format` is `dur-c-abi-layout-v1`; `abi` is `dur_abi_v1`. A consumer must
  reject an unknown format rather than guess. `target` is the concrete
  Rust target triple; `calling_convention` is `target-c`. Use the specified
  platform's C ABI, not a single register convention across platforms.
- `endianness` is `little` for the supported hosted targets.
  `artifacts` names the three files in the same output directory.
  The descriptor contains no timestamps or machine-specific paths.
- `result` specifies size and alignment in bytes, offsets of the two
  signed 64-bit C fields, and the zero failure value. `statuses` names
  the exact v1 numbers. The Rust emitter asserts the result layout at
  compile time and generates C and Rust status constants from one table.
- `exports` lists symbols in declaration order. `parameters` contains
  their C types in call order: `int64_t` for DUR integers and `uint8_t` for
  Booleans (only 0 or 1). The C return type is always the result struct.
  On success `success_value` labels its value as `int64_t` or as
  `bool01` (a Boolean encoded as 0 or 1 in the same signed field).
  The optional CLI entry `main` is not an export.

One descriptor is written last for a successfully built output. It does
not authenticate the archive, prove that a foreign binary uses this
ABI, add portability across architectures, or imply any stable-release
gate is satisfied. Do not consume an output when `build-c` exits with an
error. The platform verification harness independently checks the JSON
against known expected declarations, then compares it to `sizeof`,
`_Alignof`, `offsetof`, status constants and actual function calls in a
separately compiled and linked C program.
