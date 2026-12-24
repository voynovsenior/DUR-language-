# Native Windows AMD64 preview qualification

Use a trusted workflow checkout and the extracted ZIP's compiler and fixtures.
Run from a Windows native x64 runner with 64-bit Python, clang and Rust installed:

    python tools/genesis/preview_smoke_windows.py --dur "<extracted>/bin/dur-genesis.exe" --examples "<extracted>/examples/genesis" --report windows-smoke.json

The gate requires Windows AMD64 (including the native process check via
IsWow64Process2), PE32+ AMD64 executable headers, a native
Windows clang target and a native Windows Rust host. All compiler and program
invocations use absolute paths, argument arrays, unique temporary output files under a path containing spaces
and no shell. Rust builds explicitly for its reported host. The generated
C/Rust executables are separately inspected as native AMD64 images before
execution. No untrusted source fixture or script from an archive is executed
by the verifier: only the trusted workflow harness and generated outputs from
the known shipped fixtures.

The native success report has `passed:true, native_windows:true,
host_dev_test:false` and 121 checks: canonical IR1–6, source and wire check and
runtime values, structural recovery, signed division/remainder and bitwise
edges, nested branches, trap reasons/order, fuel/trace, source-only imports,
canonical C/Rust imports for all six shipped examples and all 18 actual target
executions (C, Rust, Python). It also records binary SHA-256, version, host,
compiler target and Rust host. A failing check produces nonzero exit status.

A deliberately separate Linux-only harness regression can be run with
`--host-dev-test --cc cc --rustc rustc`; its successful report records
`native_windows:false,host_dev_test:true` and 106 checks, omitting Windows
architecture assertions. CI release gates must never use this option. Linux
passing is not Windows verification or a machine certification.
