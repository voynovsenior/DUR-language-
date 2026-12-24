# Genesis IR6 source-import / template / Studio preview evidence

Development slice from exact parent `f5fec37ffaf6cf2f6827d4e93db3abc2495fbb4a`. Linux x86-64 native integrated compiler (Rust 1.100.1, debug info/incremental disabled) SHA256 `a772977ba718d72a0e39da245707e242d951c2142f0217cd357a33c99f9932c5`. This is not a release certification.

| Qualification | Observed result |
| --- | --- |
| Focused Genesis Rust tests | 77 passed, 0 failed, 0 ignored |
| Strict all-target Clippy | passed |
| Independent C/Rust source import acceptance | 3496 checks, including 1722 actual native outputs against VM, 35 deliberate refusals, 8 legacy controls and 4 wire checks |
| Trinity IR6 independent digit-arithmetic oracle | 1100 signed/edge vectors, 10 actual routes, 11000 matching observations; 3 structural recovery/import checks |
| Deliberate OR-for-XOR mutant | 1640 expected deviations across 10 routes, 0 unexpected; negative oracle exact |
| Sentinel | 58 groups, 4 direct IR6 ARM64 Mach-O leaves; 512 mutated instruction bits and 3488 object prefix truncations rejected |
| QEMU | separate cross-generated ARM64 ELF fixture, 8 direct calls, not macOS execution |
| Studio | 9 Node tests against real DUR/Genesis CLI, including legacy Run=42, all 3 IR6 targets, latest-only controls and invalid input |
| Preview smoke | 85 local Linux checks; 26 package unit groups; 59 extracted checks in local-only test ZIP |

Counts are observations/test groups, not distinct verified programs. Defined C inputs only are compared against actual C, not undefined behavior. No general source equivalence, whole-machine proof, physical M5 execution, production Studio installer or native UI smoke in this slice. See [ADR](adr/0241-genesis-ir6-morph-sentinel.md) and [bounded proof argument](../tools/genesis/sentinel/proof-bitwise.md).

Reproduce using the freshly built executable: `cargo build --locked --bin dur-genesis --bin dur`; `cargo test --locked --test 'genesis_*'`; `python3 tools/genesis/qa/acceptance13.py --help`; `python3 tools/genesis/trinity_ir6.py --help`; `GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'`. Studio CLI integration instructions [here](STUDIO-LIVE-MORPH.md).
