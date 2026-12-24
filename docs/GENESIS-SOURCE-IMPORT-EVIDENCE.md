# Genesis Phase 6 — source import and narrow conditional verification

Experimental implementation; not a stable DUR release or a universal C/Rust translator. Parent commit `9af477a1f79b8a41c8e0cfdeb60aa62555b95d1a`. Verification machine Linux x86-64, Rust 1.100.1, Clang/LLVM 19.1.7. Exact final locally tested `dur-genesis` executable SHA-256 `1f0b2411e7f1bf0a3dcd32920743b1d199eb504134f3d1544fcd366fa08ef0f5`. Build used debug-info off and incremental off to conserve disk space.

| Check | Observed result |
| --- | --- |
| Root focused Rust test suite (Genesis IR/Morph/LLVM/recovery/Python/VM/Shield and source imports) | 39/39 passed |
| `cargo clippy --locked --offline --all-targets -- -D warnings` | passed |
| Independent source import acceptance | 58/58 (imports, edited behavior, native output, canonical metadata route, rejections/caps and capabilities) |
| Trinity source import and actual VM/C/Rust/Python export executions | 12,696 total (3,174 VM + 9,522 target) · zero mismatches; 8/8 unsupported cases rejected |
| Native controlled fixture differential | 4,428 executions, 3,030 numeric values, 932 checked overflow outcomes on DUR VM/Rust lanes, 466 witnessed C undefined-overflow cases from UBSan; no mismatch on defined values |
| Sentinel | 39/39 tests including four IR3 conditional ARM64 exact machine templates, 640 single-bit mutations rejected |
| Root real editable C and Rust source import example | both recover `square(7) = 49` |

A previous binary with an equivalent C lexer-loop spelling (`a9b36cd...`, before a Clippy-requested mechanical `while let` change) additionally detected 992 mismatches in a deliberate arithmetic mutant. This is negative-control evidence, not proof. All positive figures in the table are from the final source and stationary tested executable. Do not sum overlapping observations as unique programs. C source overflow is UB, not a purported equivalent C trap. The native foreign test harness only executes trusted checked-in fixtures; the importer itself never executes foreign input. M5 native run and general IR3 machine certification are not verified.

Reproduce (build first):

```sh
cargo build --locked --bin dur-genesis --bin dur
python3 tools/genesis/qa/acceptance6.py ./target/debug/dur-genesis
python3 tools/genesis/trinity_import.py --help
python3 tools/genesis/import_native.py --help
GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
```
