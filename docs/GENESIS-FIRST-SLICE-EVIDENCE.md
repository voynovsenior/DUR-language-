# Genesis first implementation checkpoint

Baseline: `6efdb7d3e4e4128567d7822a6dce2ad724c1b4fb` (DUR 2.1.5-dev). This is an experimental new profile, not a stable release or a change to DUR2/DUR3 VM wire protocols.

## Observed results, 2026-12-24

Environment: Linux x86-64, Rust/Cargo 1.100.1, GCC C11, LLVM 19.1.7; ARM64 Linux execution separately under QEMU-aarch64 10.0.13. No native Apple Silicon run was performed.

| Check | Result | Boundary |
|---|---|---|
| Genesis Rust integration test groups | 9/9 | IR (5), Morph (2), LLVM (2) |
| Trinity independent differential | 1,067 vectors; 3,201 observations; zero mismatches | Actual C11, Rust and original DUR2 VM on Linux x86-64. 295 expected overflow traps per target. Not a general proof. |
| Trinity negative control | 248 mismatches detected | Reversed subtraction: 124 C, 124 Rust, zero DVM. Test returned failure as expected. |
| Morph C11 arithmetic helper | 17,828 comparisons, zero mismatches | Additional oracle edge/random tests; overlapping with arithmetic properties above. |
| LLVM native x86-64 | 584 vectors; 327 values, 257 overflow traps | Real linked code, preserves output on failure. |
| Linux ARM64 | 4/4 cases | Actual cross-compiled object linked and run via QEMU, not native hardware. |
| macOS ARM64 | Valid Mach-O object produced | Cross-compilation only. |
| Sentinel | 19/19 tests; two functions proven within leaf-copy/constant profile | Identity and constant result on an actual cross-compiled Mach-O object, arithmetic outside scope reports UNVERIFIED. Mutated instructions/addresses/return/status and malformed input are rejected. |
| Independent CLI acceptance | 30/30 | Includes round-trip, both native exports, no overwrite and unsupported rejection. |
| Legacy comparison | 30/30 byte-equivalent observations against separately compiled baseline | Existing CLI, DVM formats and state/rollback selected observations, not the complete release gate. |

These are overlapping checks and must not be summed into a universal security score. A separate complete legacy suite and native M5 run are required before any broader readiness claim. Neither Morph imports nor distributed blockchain state equivalence is implemented in this slice.

## Reproduce

See [Genesis commands](../README.md), [Trinity](../tools/genesis/TRINITY.md), [Turbo](../tools/genesis/llvm/README.md), [Sentinel](../tools/genesis/sentinel/README.md), and [acceptance suite](../tools/genesis/qa/acceptance.py).
