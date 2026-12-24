# Genesis Phase42 — C linear writes, integer math, CIB1 and native Bool ABI verification

Exact parent `5164a389bc9ee5b5a00cb2c36ae2f5486da9cc9e`. Development, not Stable. Six parallel Astra 6.2 agents and root. Cloud reset interrupted staging; all source archives were restored with original SHA-256. Official Rust 1.100.1, Go 1.27.5, LLVM 19.1.7 and Electron 45.8.2 were restored and verified. Rebuilding with new cache/toolchain paths produced distinct binary hashes; the original receipts remain historical, and the final receipts below are fresh checks of the rebuilt exact sources.

## Rebuilt exact local pins

- `dur-genesis` `e5f7f1d1bc92c0873918d41089b290e8ec1a5e9b8222985b76b63a9b57280ac7`
- `dur` `84a89fbe0cda173cb15ddf2e2bbd359c98bdfe798a635f8b67cd34ddfba6c91e`
- `dur-next` `f3d9e0519079c99c3d3b85a6ad614d5ccc687befd2667f00d83dd54c921d68ac`
- Exact parent rebuild `dur-genesis` `ad4afc590c7a1621b2de81b6282c5fc2fc9b7c01098a3cf834cb79fb8128db3e`.

Fresh Linux preview 226 checks, 26 package unit tests, 3 independent C oracle tests. No M5 or physical device claim.

- C11 source-only initial explicit mutable root assignments, plus ten compound integer operations. Same-type witness required for arithmetic/implementation-defined shifts and overflow; dynamic total bitwise allowed. No mutation of parameters/const, aliases, conditional writes or general C import. Native original C11 UBSan `-O0`/`-O2` and separate C/Rust/Go/CPython exporters. [Scope](GENESIS-C-MUTATION-MORPH.md) · [independent acceptance](../tools/genesis/qa/ACCEPTANCE39.md).
- Pure DUR Next checked `abs`, `gcd`, `lcm`, Euclidean negative domain handles MIN safely; zero, overflow and explicit errors. 2,470/2,470 independent Python bigint-oracle tests plus 3 authority/pure checks fresh after reset. Native `05f39b2e6e146c652514fc110f21bfe3423887515a3b860a215e36243b07db8f`. [Math](GENESIS-INTEGER-MATH.md).
- Native DUR-written canonical CIB1 constant-only bytecode encoder and validating inspector, including shape and exact bytes with first checked trap. Fresh 1,277 groups (639 wire/result, 80 ordered wire/trap,10 source refusals,544 malformed refusals,4 authority). Rebuilt emitter `1eb752a2cdec89d6f600cc7e34c3fce6990d70e1ed0224219af7e7ea48912766`; inspector `1fb696bf7e4e85082c5633cf88c8e7fc5a15262d0bb7c1cca3d9740beede12d3`. Original LE→BE mutation detected. Not DVM or native execution of input. [Bytecode](GENESIS-SELFHOST-BYTECODE.md).
- Independent narrow x86_64 SysV ELF Bool ABI identity/not/eq/ne, canonical uint8 values and explicit noncanonical rejection with no output store. Earlier same-source exact native exhaustive 131,584 calls (12 canonical actual VM,131,572 invalid ABI), 896 selected bit mutants, 4,928 truncated prefixes. Fresh whole Sentinel test below. No general certificate, no claim of arbitrary executable verification. [Machine profile](../tools/genesis/sentinel/proof-l5-ir8-bool-abi-elf.md).
- Studio matching bracket preserves nested `()`, `[]`, `{}` and skips quotes/line/block comments. Unicode-aware offsets, explicit mismatches refused, no source changes. 129/129 Node, 5/5 packaging, actual fresh sandboxed bundled-layout Electron smoke `ok:genesis-editor-bracket`; 1600×1000 screenshot line8:1 offset136. No publisher signature or exact user Mac installation claim.

Fresh independent full three-suite requalification on the rebuilt exact candidate/reference: **8,567 positives, 2,506 expected mutant changes, zero unexpected**. C11 3,609 positives /1,309 expected mutations (228 refusals, native UBSan), Python prior 2,912/1,020, dynamic enum 2,046/177 with 3,708 constructor ordering controls, six prior dynamic wire comparisons exact. [Raw exact receipts](evidence/phase42/). Both binaries rehashed unchanged after all gates. Sentinel freshly repeated all 191/191 with pinned restored LLVM and Z3, zero failures or skips; runtime 61.006s. The native Bool byte-domain checks came from this test suite, not a simulator.

Separate authored C CLI lane freshly retested on rebuilt exact candidate/reference: 330 original and 256 mutant vectors, 1,758 VM source/wire/recovered, 1,172 actual native C11 O0/O2 UBSan, 168 real C/Rust/Go/CPython reexports; 256 intended changes, no unexpected, three exact legacy source+IR and three structural recovery, 16 static plus 10 other fail-closed cases. [Raw receipt](evidence/c-mutation-morph-acceptance.json).

Fresh focused compiler qualification: 274 focused Rust tests +2 library +10 external native reruns, zero failures, all-target Clippy with -D warnings passed.
