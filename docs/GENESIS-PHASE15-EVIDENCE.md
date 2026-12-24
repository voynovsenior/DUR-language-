# Genesis phase 15 — Python input, symbolic machine validation, Studio packaging

Exact parent `3775130e00247ee715f030af2c032363d3b89c26`. Full prior frontend CI 662/662, zero failed/ignored, [run](https://github.com/voynovsenior/DUR-language-/actions/runs/51569318498); prior dedicated qualification [passed](https://github.com/voynovsenior/DUR-language-/actions/runs/51569318607). Primary Genesis was fast-forwarded to that parent. New stage is separate pending its CI. Integrated debug CLI SHA256 `f543f7225b73e68c4e40b500752ecac78548cb6b11185c4c300caa459e857fbe`, release `fc9ab8452d6ffb72da8e3841f884f61ac7e2bee67cd5ae81c26d917d3ead5c28`.

| Qualification | Observed |
| --- | --- |
| Focused Genesis Rust + all-target strict Clippy | 80/80, zero failed or ignored; lint passed |
| Python import independent acceptance | 4915/4915 checks incl. 1210 actual CPython return comparisons, prior legacy14, refusal57 |
| Trinity prior C/Rust and new Python source routes | 11,000/11,000 plus separately 6,083/6,083 (869 vectors × 7), 3+1 structural roundtrips |
| Negative control | XOR→OR exactly 1640 prior and 1148 Python intended differences, zero unexpected |
| Sentinel | 63/63 groups, 7 actual composed ARM64 object functions, 960 single-bit mutations: 952 refused, 8 proved equivalent, 7952 truncated objects refused; separate 7/7 ARM64 Linux QEMU |
| Studio | 9 Node tests, 5 preview packing gate tests and 4 original tests; exact release binaries injected into official Electron 45.8.2, actual Linux headless renderer+IPC smoke exit 0 and marker `ok:genesis-ir6`; missing Genesis negative exit 1 |
| Package | 26 unit groups, 86 native Linux smoke; 75 extracted checks from local-only placeholder-commit ZIP, 109 Windows host-development checks on Linux (not Windows proof) |
| Performance | [native microbenchmark](benchmarks/GENESIS-IR6-BITWISE-LINUX-X64.md), identical checksum across all 4 toolchains, 5 measured repeats × 5M calls each |

No staged native Mac/Windows archive has been confirmed; the user M5 is offline. The prior f5fec native Mac job was cancelled in queue, prior successful Mac preview is preserved. Neither full Python support nor general native machine proof nor Stable is claimed. [Contract](adr/0242-genesis-python-source-and-bitwise-proof.md).
