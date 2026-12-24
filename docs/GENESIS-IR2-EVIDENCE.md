# Genesis second checkpoint — IR2 locals and calls

Parent: `ed1c5b64057b88bda2a7a95eae502bfdbf4b89c6`. Existing admitted IR1 canonical bytes remain unchanged. IR2 is selected only when an extended operation is present. See [ADR 0233](adr/0233-genesis-ir2.md) for admission, exact ordering, initialization, bounded acyclic calls and first overflow behavior.

## Observed results, 2026-12-24

Environment: Linux x86-64, Rust/Cargo 1.100.1, GCC C11, LLVM 19.1.7; ARM64 Linux cross-generated static probe on QEMU-aarch64. The Apple Silicon object was cross-compiled; no native M5 test.

| Check | Result | Boundary |
|---|---|---|
| Genesis Rust tests | 13/13 (IR 8, Morph 2, LLVM 3) | Includes old profile and new source/wire rejection. |
| Morph native outputs | 26 executables, expected value or overflow | C11 and Rust, checked locals/calls incl unused overflowing argument. |
| Trinity IR2 | 1,431 vectors × C/Rust = 2,862 real executions, zero mismatches; 399 expected traps per target | Independently evaluated pure IR2 fixture source; no IR2 DVM support asserted. |
| Negative control | 880 observed C/Rust mismatches, failure exit | Mutated subtraction and argument order; all 11 malformed inputs rejected. |
| Trinity IR1 regression | 3,201 observations, zero mismatches | C/Rust/DUR2, same Phase 2 binary. |
| LLVM IR2 x86-64 | 729 vectors, 557 values and 172 traps; failure leaves output unchanged | Real linked machine code on Linux. |
| LLVM IR2 ARM64 Linux | 4/4 | Actual ARM64 object linked and run via QEMU. |
| LLVM IR1 regression | 584/584, exact LLVM text matches per target | Three platform target IRs. |
| Sentinel | 23/23, all 448 one-bit instruction mutations rejected | Actual ARM64 Mach-O checked direct ADD/SUB leaf patterns, both overflow/success paths. IR2 remains UNVERIFIED by Sentinel; no certification of full module/linker/compiler. |
| Independent acceptance2 | 108/108 | Includes native C/Rust at O0/O2, wire and graph refusals, old IR1 bytes, LLVM IR target inspection. |
| Independent regressions | 30/30 Genesis first slice; 30/30 selected old CLI/DVM/rollback byte comparisons | Not complete platform or release gate. |

Overlapping checks are not summed into a universal safety claim. Rust clippy all targets strict passed for the new checkout. Actual M5 execution and full release gates are pending. Full old suite must be reproduced from the exact selected checkout, not a mixed target directory.

## Try it

```sh
cargo build --locked --bin dur-genesis --bin dur
./target/debug/dur-genesis check examples/genesis/calls_demo.dur
./target/debug/dur-genesis ir examples/genesis/calls_demo.dur --out calls.durir
./target/debug/dur-genesis convert calls.durir --to c --out calls.c
cc -std=c11 calls.c -o calls-c && ./calls-c   # 49
./target/debug/dur-genesis convert calls.durir --to rust --out calls.rs
rustc --edition 2021 calls.rs -o calls-rs && ./calls-rs # 49
./target/debug/dur-genesis capabilities
```

[Trinity reproduction](../tools/genesis/TRINITY.md) · [LLVM object generation](../tools/genesis/llvm/README.md) · [Sentinel scope](../tools/genesis/sentinel/README.md).
