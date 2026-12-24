# Phase19: explicit Boolean condition leaves and checked-shift Sentinel

Parent 31ea9e42481db2238f5e975981e6653076aadf94. Exact local integrated
Linux x86_64 debug compiler SHA256
66742544c74c6399078c970881e01200eff06a4ba745e5c76d3e630c24bf383a.
Rust 1.100.1, pinned lock file, offline, incremental/debug info disabled.

- 109/109 focused Rust tests and strict all-target Clippy.
- Core 42 groups, prior 8/8 example wires identical; explicit true/false
  conditions lower to existing comparison/branch, validate both arms,
  reject Boolean values and numeric truthiness.
- Foreign import 14/14 groups; 24 actual Rust/Python native source cases,
  six active/skipped division cases, C macro-based Boolean forms remain
  rejected. No new wire instruction or header.
- Trinity positive 13,552/13,552 (1694 vectors × 8), 6,776 exact fuel,
  30 trace/budget, three canonical literal-profile and three recovery
  structures, 10 unsupported Boolean-value tests. Negative mutant
  1,760 intended differences, zero unexpected.
- Prior short-circuit regression 13,552/13,552 plus exact fuel/trace and
  independent acceptance 16,448/16,448.
- Sentinel 70/70 groups: two exact direct checked shift leaves, left 44
  bytes and right 36 bytes under ARM64 ABI. New 640 single-bit mutations,
  1,504 truncated object prefixes, 80 symbol prefixes rejected. Exact
  source replay, wrong source rejection and no module certificate.
  [Independent arithmetic argument](../tools/genesis/sentinel/proof-shifts.md):
  count guard, left shift inverse representability, right floor division,
  status and no write on failure. Separate ARM64 Linux ELF with identical
  selected words passed 20/20 QEMU calls, not native Mac or whole-program
  proof. Fixture decoded SHA256
  31b5f413bec4533ccef98c259f57a3f38fcc2f9a6b7f664441e28cb7520ecb13.
- Portable Linux 135 checks; extracted local qualification test ZIP 106
  (zero placeholder commit not distributed); Windows harness on Linux 164
  (not Windows proof). Package unit 26, Studio packaging 5, Node 11/11.
- Actual official Electron Linux 45.8.2 runtime with sandbox enabled,
  BrowserWindow and renderer IPC, Run42 + IR6/IR7/logical/Bool Live Morph
  (C/Rust/Python) + invalid buffer refused, marker ok:genesis-bool exit0.
  Runtime ZIP SHA fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3,
  embedded legacy dur SHA 02a3cc769596e97f58fcf318f96f390cffae0a3e9e40cd22388943e31a9fb695,
  Studio main.cjs SHA af1144ddaef4eb8593a6f76a41747f195238f69604c3d56b3936c1d295c9da38,
  marker SHA 6926572c9a1e4252f2db71c8cbec891d5803fed9ed96a3bb2afd40686a84947a.

Reproduce:
```sh
cargo test --locked --offline --test 'genesis_*'
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline --bin dur-genesis --bin dur
GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
python3 tools/genesis/trinity_bool_literals.py --dur target/debug/dur-genesis --llvm-bin /usr/lib/llvm-19/bin
python3 tools/genesis/trinity_bool_literals.py --dur target/debug/dur-genesis --llvm-bin /usr/lib/llvm-19/bin --negative-control
```
All observations are finite and may reuse inputs; never count them as unique
programs or mathematical proof. Only direct selected Sentinel leaf templates
under the documented assumptions receive the limited proof claim. No
stable release, actual user M5 test, general Boolean type or complete IR7
proof. New exact stage CI and native packages pending.
