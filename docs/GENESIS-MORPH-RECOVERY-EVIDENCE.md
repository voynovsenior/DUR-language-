# Genesis fourth checkpoint — Morph recovery, Python and source-bound Sentinel

Parent: `27dc75f0d19d03f5fecf9e1ad62071e2a22b1a4d`. Read [ADR 0235](adr/0235-genesis-recover.md) and [reverse import contract](DUR-GENESIS-MORPH-IMPORT.md). The new paths recover editable DUR source from admitted canonical DURIR 1–3, then lower the recovered source through the actual frontend and require equal function names, parameters and operations (source positions necessarily change). Original comments and local names are not recoverable. C11/Rust import requires both the unchanged generated target source **and** matching `.durir`; edits or mismatched metadata are refused without executing the target. This is not arbitrary C/Rust or binary decompilation.

## Observed results, 2026-12-24

Native Linux x86-64, Rust/Cargo 1.100.1, GCC C11, Python 3.12.16; physical M5 not tested. No new machine instruction scope is claimed.

| Check | Result | Boundary |
|---|---|---|
| Recovery Rust tests | 3/3 groups, 9 round-trip programs | Actual typed lowering and equality, collision-free generated local names, invalid/nonrepresentable wire rejected. |
| Reverse import tests | 2/2 groups, 6 successful C/Rust restorations, 20 rejection cases | Unchanged generated target and matching IR only. |
| Python target | 3/3 Rust integration tests + 1,535 actual generated Python executions, 1,337 results and 198 expected traps | Explicit checked signed i64, valid typed inputs only, calls and lazy branches. |
| Trinity recovery differential | 4,891 distinct IR1–3 vectors × 6 paths = 29,346 observed executions, zero mismatches; 823 expected trap vectors per path | Actual C, Rust, Python, recovered→Python, import C→Python, import Rust→Python. 33/33 roundtrip, equality and rejection checks. |
| Trinity mutation | 6,270 discrepancies detected, exit 1 | Six paths detect intentionally faulty subtraction, calls and branch source compared with frozen independent oracle. |
| Sentinel source replay | 31/31 suite tests | Fixed compiler invocation on bounded source; canonical IR must match byte-for-byte before independent IR1 machine leaf check. Changed input, tool errors and timeouts fail closed. Binds exact compiler/source/IR/object hashes; not independent proof of source frontend or entire linked binary. |
| Independent acceptance4 | 164/164 | 12 old wire checks, 36 deterministic recover/re-lower, 24 verified C/Rust reimports, 36 real Python outputs/traps, 55 refusals, 1 capabilities. |

Overlapping checks are not a universal proof, security audit, or native Apple Silicon certification. IR2 and IR3 machine validation is still UNVERIFIED. Existing DUR 2.1.5 stable release gates remain separate.

## Try it

```sh
cargo build --locked --bin dur-genesis --bin dur
./target/debug/dur-genesis ir examples/genesis/branch_demo.dur --out branch.durir
./target/debug/dur-genesis convert branch.durir --to c --out branch.c
./target/debug/dur-genesis import branch.c --from c --ir branch.durir --out restored.dur
./target/debug/dur-genesis check restored.dur
./target/debug/dur-genesis convert restored.dur --to python --out restored.py
python3 restored.py # 42
```

[Trinity reproduction](../tools/genesis/TRINITY.md) · [Python target](../tools/genesis/python/README.md) · [Sentinel source binding](../tools/genesis/sentinel/README.md).
