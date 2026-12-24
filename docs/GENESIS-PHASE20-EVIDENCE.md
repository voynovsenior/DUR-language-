# Phase20: usable developer tests, literal shifts and proof inventory

Parent 68c4cc404e046d8bdc7ecf1e946fdd7e804ab93b. Exact Linux x86_64 debug
dur-genesis SHA bea64a04173ea7ea1bcae30e35b83fdf4d48a50a9ccac6e283adc76c0411f131,
legacy dur d69cf1894dc7d06913b69b5b38af0d77c8a01606dedaf471662509575fb634aa.
Pinned Rust 1.100.1 offline, same Cargo.lock, debug info/incremental disabled.

| Actual evidence | Outcome |
|---|---|
| Focused Rust | 116/116 + dedicated 1/1 lib fuel failure test |
| Strict all-target Clippy | pass |
| DPM independent | 222/222 on integrated binary; 6 separate tests |
| DPM test alias | exact same report and exit code on dur project test, dur test and dur-genesis project test |
| Foreign signed literal shifts | 20 focused groups including 34 native foreign Rust/Python executions |
| Prior imports and IR | 12 and 12 byte-identical; prior IR7 QA 1358/1358 |
| Sentinel all tests | 84/84, real LLVM19 unsupported IR4 fixture; independent inventory 9/9 |
| Portable local smoke | 139; extracted local qualification test ZIP 113 |
| Windows host harness | 168 on Linux, not native Windows proof |
| Package unit tests | 26 |
| Studio real Node | 11/11 |
| Linux actual Electron BrowserWindow renderer+IPC | exit0 ok:genesis-bool |

DPM mixed 8 test case: 4 pass, 4 fail (nonzero/overflow/div0/invalid shift),
65,552 suite fuel including 65,534 in one test; exact value, fuel and trap
location agree with direct VM. All results included even on failure. Bounds
32 admitted /33 refused, stale or missing lock and wrong arity refused,
no output files or implicit main execution. Whole source snapshot limits
remain; no dependency-aware test linking or arbitrary native execution.

Sentinel inventory real pinned fixture counts: IR1 6/6 all leaves; mixed
IR1 2/3; IR3 4/5; IR5 2/3; IR6 direct 4/5; IR6 composed 7/8; IR7 shifts 2/3.
IR2/4 canonical fixtures list zero supported proofs. One shift bit mutation
reduces IR7 to 1/3, both to 0/3, mismatch returns zero leaves and exit3.
Inventory never certifies whole programs, linkage, or machine code outside
the existing narrow proof profiles. Source replay uses an explicitly
trusted compiler snapshot, not an independent frontend proof.

Electron 45.8.2 official archive SHA fac4e412c83c71d4fe78c098aba46486db84e76e7511bce28dfe914ee2c737a3.
Injected exact binaries above; main.cjs SHA af1144ddaef4eb8593a6f76a41747f195238f69604c3d56b3936c1d295c9da38.
Fresh actual native Linux renderer and IPC in headless mode, sandbox
enabled, legacy Run 42, IR6/IR7/logical/Bool Live Morph C/Rust/Python;
marker SHA 6926572c9a1e4252f2db71c8cbec891d5803fed9ed96a3bb2afd40686a84947a.
No new DPM UI, physical user M5, or native Windows claim from this run.
Locally extracted test ZIP zero-placeholder commit not distributed.

Reproduce in exact qualification CI:
```sh
cargo test --locked --offline --test 'genesis_*'
cargo test --locked --offline --lib genesis_project::tests
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline --bin dur-genesis --bin dur
python3 tools/genesis/qa/acceptance18.py target/debug/dur-genesis --reference /path/to/parent/dur-genesis --dur target/debug/dur
GENESIS_PROJECT_DUR="$PWD/target/debug/dur-genesis" python3 -m unittest discover -s tools/genesis -p test_project_suite_independent.py
GENESIS_SENTINEL_DUR="$PWD/target/debug/dur-genesis" GENESIS_SENTINEL_LLVM_BIN=/usr/lib/llvm-19/bin python3 -m unittest discover -s tools/genesis/sentinel -p 'test_*.py'
```

All finite observations can overlap. They are not unique program counts,
formal arbitrary-code proofs or stable certification.
