# Phase18 experimental qualification

Parent: 298fab7774fa4ef0c0c76653cedd22b523eb4ba1.
Local Linux x86_64 debug dur-genesis SHA-256:
ef543fcd17383827d37c0ff23c19d19ca42265b61556ca9369dc07e173e183f7.
Rust 1.100.1, Cargo.lock dependencies verified, offline build,
CARGO_INCREMENTAL=0, CARGO_PROFILE_DEV_DEBUG=0, CARGO_PROFILE_TEST_DEBUG=0.

The frontend lowers logical operators to validated terminal trees. No new
wire instruction or version; canonical examples from seven prior profiles
retain byte-identical wires and exports. The terminal source span preserves
the original else arm even when NOT exchanges the emitted branches.
Logical syntax depth is separately guarded (64 nesting transitions during
continuation planning); emitted operations are bounded at each push. See
ADR 0245. Truthiness and Boolean-valued general IR remain unsupported.

| Qualification | Observed |
|---|---|
| Focused Rust + strict all-target Clippy | 102 passed, zero failures; lint passed |
| Independent Core QA | 16,448/16,448; baseline rejects new logical example as expected |
| Foreign source importer | 19 groups, 24 actual native C/Rust/Python source executions |
| Trinity | 1,694 vectors × 8 actual paths = 13,552 matches; 6,776 fuel; 27 trace/budget checks |
| Mutated OR -> AND | exactly 672 expected differences, no unexpected |
| Branch bounds | 16/17 branches, 4096/4097 instructions, 65536/65537 expanded operations tested |
| Native C O0/O2 UBSan + linked x86-64 LLVM | 126/126 values/traps; output unchanged on failure |
| Legacy bytes | 49/49 IR/Morph/LLVM outputs |
| Existing Sentinel | 64/64 tests; no new proof scope |
| DPM | 134/134 |
| Native local portable smoke / local extracted test ZIP | 122 / 96 |
| Windows development harness on Linux | 149; not native Windows |
| Package groups, Node tests | 26, 10 |
| Actual official Electron Linux renderer + IPC | exit0, ok:genesis-logical |

Electron 45.8.2 Linux official archive SHA-256
fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3.
Injected actual legacy dur hash 98b6914f2194daeb079448de5725a11851fc586233f1ad0324462ffe65bef4df and exact Genesis binary above; main.cjs hash
166b3769711aba13cb1ce2547722c3aa9216c44b6f3e751e9041d977795bcba2.
Real headless BrowserWindow with sandbox enabled, Run 42, IR6/IR7/logical
C, Rust, Python Live Morph, invalid source output cleared. Marker hash
da442976ab310161e7f7930924320328bbdf82305a41d0c4559beccf98658e20.
The locally extracted test ZIP used a zero-placeholder commit only for
qualification; it is not distributed as an authentic Git commit artifact.
Native Windows/macOS UI requires exact CI; previous native Windows passed.

Reproduce with the pinned toolchain and exact parent binary:

    cargo test --locked --offline --test 'genesis_*'
    cargo clippy --locked --offline --all-targets -- -D warnings
    cargo build --locked --offline --bin dur-genesis --bin dur
    python3 tools/genesis/qa/acceptance17.py target/debug/dur-genesis --reference /path/to/parent/dur-genesis
    python3 tools/genesis/qa/branch_resources.py --dur target/debug/dur-genesis --baseline /path/to/parent/dur-genesis --repo /path/to/parent/checkout --llvm-bin /usr/lib/llvm-19/bin
    python3 tools/genesis/trinity_short_circuit.py --dur target/debug/dur-genesis --llvm-bin /usr/lib/llvm-19/bin
    python3 tools/genesis/trinity_short_circuit.py --dur target/debug/dur-genesis --llvm-bin /usr/lib/llvm-19/bin --negative-control

Some counts overlap by design (comparisons of the same input along multiple
paths and checks of VM fuel/traces). Do not combine them into unique program
counts. Scope remains experimental scalar IR; not formal whole-program or
machine-code certification, general types, memory safety, OS isolation or
stable release.
