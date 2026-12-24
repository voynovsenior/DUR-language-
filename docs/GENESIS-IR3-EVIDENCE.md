# Genesis third checkpoint — IR3 terminal conditionals

Parent: `6bb0c5cf4938c8946a04a9d51d21a8dcc32a04a4`. IR1/IR2 canonical bytes and existing exports remain unchanged for tested inputs; IR3 is selected only when a new instruction occurs. See [ADR 0234](adr/0234-genesis-ir3-terminal-branch.md). The supported conditional is a single terminal `if/else` using a signed comparison, with one return in each arm. Shared immutable locals and admitted calls are available. Nested conditionals, loops, mutation and general CFG remain outside this profile.

## Observed results, 2026-12-24

Linux x86-64, Rust/Cargo 1.100.1, GCC C11, LLVM 19.1.7; ARM64 Linux tested via QEMU. The macOS ARM64 object is real cross-compiled Mach-O, not a native M5 run.

| Check | Result | Boundary |
|---|---|---|
| Genesis Rust groups | 16/16 (IR 10, LLVM 4, Morph 2) | Includes older profiles and explicit refusals. |
| Morph native fixture programs | 74 compiled/executed (48 new), expected results/traps | Checked C11/Rust and all six comparisons, genuinely lazy branch. |
| Trinity IR3 | 2,393 fixtures × C/Rust = 4,786 native observations; zero mismatches; 129 expected traps per target | Independent source oracle. 11 malformed inputs rejected. No DVM IR3 claim. |
| Trinity IR1/IR2 regressions | 3,201 + 2,862 observations, zero mismatches | Same Phase 3 executable; separate DVM only for IR1. |
| Trinity IR3 negative control | 962 mismatches detected, exit 1 | Reordered signed comparison and swapped arms; 481 per backend. |
| LLVM IR3 host | 1,535 native executions, 1,337 results and 198 overflow traps | Failure leaves supplied output unchanged; six signed predicates and eager condition/lazy arms. |
| LLVM IR3 ARM64 Linux | 5/5 | Actual static object linked and executed via QEMU. |
| LLVM IR1/IR2 regressions | 584 + 729 actual observations pass | LLVM IR text byte-identical across three targets for old fixtures. |
| Sentinel | 27/27 suite tests; all 512 new single-bit mutants rejected | Checked machine NEG and MUL (low/high halves and signed overflow test) added to direct checked ADD/SUB and copy/constant. Only narrow IR1 leaf patterns are proven within decoder/ABI model; IR2/3 are UNVERIFIED. |
| Independent acceptance3 | 250/250 | 80 actual C/Rust O0/O2 tests; 81 IR/roundtrip/exports/check; 60 LLVM text; 24 expected refusals; 4 old wire comparisons; capabilities. |

Tests overlap and do not certify every possible program or general compiler correctness. Full old suite and native M5 remain separate verification obligations.

## Try it

```sh
cargo build --locked --bin dur-genesis --bin dur
./target/debug/dur-genesis check examples/genesis/branch_demo.dur
./target/debug/dur-genesis ir examples/genesis/branch_demo.dur --out branch.durir
./target/debug/dur-genesis convert branch.durir --to c --out branch.c
cc -std=c11 branch.c -o branch-c && ./branch-c   # 42
./target/debug/dur-genesis convert branch.durir --to rust --out branch.rs
rustc --edition 2021 branch.rs -o branch-rs && ./branch-rs # 42
./target/debug/dur-genesis llvm branch.durir --target arm64-macos --out branch.ll
```

[Trinity reproduction](../tools/genesis/TRINITY.md) · [LLVM object generation](../tools/genesis/llvm/README.md) · [Sentinel scope](../tools/genesis/sentinel/README.md).
