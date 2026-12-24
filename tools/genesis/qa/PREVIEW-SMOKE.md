# Genesis 3.0 development preview native qualification

Run the trusted native release executable after extracting its archive. Point
the fixture argument at the **extracted package's** shipped Genesis examples,
not a separate source checkout:

    python3 tools/genesis/preview_smoke.py \
      --dur /path/to/extracted/bin/dur-genesis \
      --examples /path/to/extracted/examples/genesis \
      --report preview-smoke.json

For a checkout smoke, omit `--examples`. The script requires Python 3, a native
C compiler (`--cc`, defaults to `cc`) and Rust (`--rustc`, defaults to
`rustc`). It does not need Cargo, network access, LLVM tools, shell invocation,
or any local installation of Genesis. Use only a trusted archive and fixtures.
This check runs Linux/macOS host binaries natively; it is not cross-compilation
or certification. No Mac result is implied by Linux passing.

The report records the compiler's exact version, its SHA-256 before/after
execution, host and native tool versions, and 73 successful checks:

- Canonical IR1–5 headers, checking and execution both from source and wire,
  recovery structure (excluding source spans only) and recovered values.
- All four nested branch leaves, signed division/remainder with truncation
  towards zero, zero-divisor and overflow traps, exact fuel boundary, a
  deterministic bounded trace, first-error ordering and lazy branch selection.
- Metadata-free C and Rust source imports and their recovery results.
- Three actual decimal witnesses (42, 4, -32) each compiled and run on the
  host through C and Rust or interpreted through Python.

All temporary code and executables are confined to a temporary directory.
A failing check or missing tool returns nonzero. Results are finite smoke
coverage; independent differential and LLVM target suites remain separate.
