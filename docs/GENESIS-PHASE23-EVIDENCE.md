# Phase23: typed scalar IR8 — local evidence, experimental

Base: defd847da7bb296981adeab8e69ce4acba290612. Exact Linux x64
debug compiler SHA-256 83d49069193d2b0748aa1397d0b5c98adc052fcbe11f3b0b159856052b64a8b5.
Toolchain Rust 1.100.1, locked offline build (incremental and debug info
disabled). The legacy CLI remains separate.

```sh
dur-genesis typed run examples/genesis/typed_demo.dur
dur-genesis typed run examples/genesis/typed_demo.dur --function flip --arg false
dur-genesis typed convert examples/genesis/typed_demo.dur --to go
dur-genesis typed ir examples/genesis/typed_demo.dur --out typed-demo.durir
```

Actual main result 42. A typed Boolean result is JSON tagged rather than
implicitly converted to an integer. See ADR 0249 for the wire, ABI, fuel,
source limits and admitted condition syntax. IR1–7 defaults remain unchanged.

| Gate | Observed |
|---|---|
| Focused Rust | 145 pass, 3 external gates separately executed and passed |
| Clippy | strict all targets pass |
| Independent QA acceptance20 | 2410/2410 |
| Foreign targets | 76 actual typed C/Rust/Python/Go observations across 19 fixtures each |
| LLVM host x64 | 8952/8952: 2803 values, 595 arithmetic failures, 5554 invalid Boolean-byte refusals |
| LLVM relocation | ARM64 Mach-O and ELF, x64 ELF; no native ARM64 execution asserted |
| Existing Sentinel | 90/90; **not** a proof of IR8 |
| Time Machine | 10/10; typed tagged trace and integer legacy preserved |
| Preview | Linux 171; locally extracted ZIP 141; Windows harness on Linux 202; package groups 26 |
| Studio | Node 37/37, package layout 5/5, actual official Electron 45.8.2 Linux x64 sandboxed renderer/IPC, marker ok:genesis-ir8, exit 0 |

Independent QA includes actual typed VM, fuel, traces, recovery,
malformed wire/source refusal, real target comparisons and prior profile
controls. Actual LLVM test checks no output write on failure and one-byte
Boolean versus eight-byte integer outputs with neighboring sentinels.
Go 1.27.5 official Linux SDK archive SHA-256
174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91.

Reproduce with `cargo test --locked --offline --test 'genesis_*'`,
the explicit native gates in `.github/workflows/genesis-phase23.yml`,
`tools/genesis/qa/acceptance20.py`, and `tools/genesis/llvm/smoke_ir8.py`.
Studio typed profile only applies to Live Morph; Run and DPM remain
legacy. Explicit typed source recovery is exact only where canonical
source reconstruction regenerates the same wire. No native Mac/Windows
IR8 execution, arbitrary formal proof, general generics, mutable variables,
loops, typed DPM, performance superiority or stable release claimed.
