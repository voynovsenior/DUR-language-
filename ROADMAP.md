# Roadmap
- [ ] Freeze core grammar and semantics; ADRs for unresolved features
- [ ] Modular Rust lexer/parser/AST and diagnostics
- [ ] Name resolution and static type checking
- [ ] Formal ownership model and borrow checker
- [ ] Capability/effect checker
- [ ] Typed HIR/MIR and verifier
- [ ] Native backend and ABI
- [ ] Deterministic bytecode specification and DVM
- [ ] Standard library and package tooling
- [ ] Fuzzing, differential testing, independent audit
- [ ] DURchain implementation on DUR
- [ ] DUROS integration
Existing alpha interpreter is not the finished compiler.

Phase40 local implementation evidence: [payloads, conditional Go, pinned packages, shared parser, machine comparisons](docs/GENESIS-PHASE40-EVIDENCE.md). Stage qualification remains separate from Stable acceptance.

Phase41: [implemented and tested bounded enum, Python, collections, constant IR, ARM64 and Studio](docs/GENESIS-PHASE41-EVIDENCE.md). Full release gates remain pending.

Phase42: [tested C root mutation, standard math, constant bytecode, x64 Bool L5 and Studio](docs/GENESIS-PHASE42-EVIDENCE.md); remote release gates remain pending.

Phase43: [tested native components, scoped Sentinel report, Python writes, DVI1 and Studio](docs/GENESIS-PHASE43-EVIDENCE.md). No full compiler or correctness certificate claim.

Phase44: [logical scalar resource budgeting, conditional C, sorted table, typed return and ARM64 Bool profile](docs/GENESIS-PHASE44-EVIDENCE.md). No OS memory claim.

Phase45: [tested ranges, DPM budget, L4 evidence and Studio](docs/GENESIS-PHASE45-EVIDENCE.md). Native GUI CI remains a release gate.

Phase46: [native-object build path, integrity SDK, bounded Go loops, typed bytecode and Shield](docs/GENESIS-PHASE46-EVIDENCE.md). Native targets and proof scope remain explicit.

Phase47–54 locally implemented checkpoints (experimental, qualification remains separate):
- [Phase 47 evidence](docs/GENESIS-PHASE47-EVIDENCE.md)
- [Phase 48 evidence](docs/GENESIS-PHASE48-EVIDENCE.md)
- [Phase 49 evidence](docs/GENESIS-PHASE49-EVIDENCE.md)
- [Phase 50 evidence](docs/GENESIS-PHASE50-EVIDENCE.md)
- [Phase 51 evidence](docs/GENESIS-PHASE51-EVIDENCE.md)
- [Phase 52 evidence](docs/GENESIS-PHASE52-EVIDENCE.md)
- [Phase 53 evidence](docs/GENESIS-PHASE53-EVIDENCE.md)
- [Phase 54 evidence](docs/GENESIS-PHASE54-EVIDENCE.md)

The requested long-term Genesis capabilities (full ownership/borrow/effect semantics, general concurrency, comprehensive LLVM targets, complete multi-language import, proof-carrying certification, mature SDK/Studio and Stable release) remain individually gated; no total-completion claim. DUROS device work is deferred until the language is further complete.

Phase55: [pinned TypeScript, DURQ1 model, CIB8 and actual tri-bitwise Sentinel](docs/GENESIS-PHASE55-EVIDENCE.md); no Stable claim.

Phase56: [Java export, reusable Trinity, measured native benchmark, CIF8 meter, batch inference and ordered arithmetic model](docs/GENESIS-PHASE56-EVIDENCE.md); no Stable claim.

Phase57: [actual WAT, native Trinity vectors, checked multiply, autodiff and graph Time Machine](docs/GENESIS-PHASE57-EVIDENCE.md). Historical C CI correction and forward exact export capability validation are separate from compiler changes.

Phase58: [Zig export; finite Trinity UI; bounded gradient and graph admission; ordered arithmetic machine proof](docs/GENESIS-PHASE58-EVIDENCE.md). Phase50 experimental prerelease has native installers. Full Core/Shield and general formal machine certification remain unimplemented; no Stable claim.

Phase59: [Kotlin export, JavaScript path fix, checked loss/gradient, graph evidence and affine machine validation](docs/GENESIS-PHASE59-EVIDENCE.md). Full general Core, ownership/concurrency and certification remain gated.

Phase60: [two scalar type parameters, C# export, FIFO and explicit formal preconditions](docs/GENESIS-PHASE60-EVIDENCE.md). General traits, ownership/concurrency, arbitrary equivalence and complete certification remain gated.

Phase61: [annotated JS import, empty scalar marker bounds, UTF-8 and conditional receipt replay](docs/GENESIS-PHASE61-EVIDENCE.md). Full general traits, ownership/concurrency, arbitrary import and general certification remain gated.

Phase62: [Java source import, explicit static scalar trait method, DTR1 and conditional call proofs](docs/GENESIS-PHASE62-EVIDENCE.md). General trait dispatch, concurrency, memory and general machine certification remain gated.

Phase63: [Swift, two static methods, DTR1/JSON and conditional eager local proof](docs/GENESIS-PHASE63-EVIDENCE.md). All 13 requested target export text profiles now exist for checked scalar IR8; broader project migration and complete import matrix remain separate goals.

Phase64: [bounded real parallel VM jobs, explicit TS import, DPM fmt-check and relational proof](docs/GENESIS-PHASE64-EVIDENCE.md). General shared-state concurrency, async/await and arbitrary program proofs remain gated.

Phase65: bounded task DAG, C/Rust locked project export, pinned IR cache, and bounded module contract checking: [evidence](docs/GENESIS-PHASE65-EVIDENCE.md). General language async, arbitrary import/export, and complete machine verification remain open.

Phase66: bounded typed spawn/await source, read-only exact project Morph verification, local dependency audit and independent module receipt recheck: [evidence](docs/GENESIS-PHASE66-EVIDENCE.md).

Phase67: [bounded terminal scalar match, actual native project Trinity, pinned dependency plan/lock and first-outcome contracts](docs/GENESIS-PHASE67-EVIDENCE.md).

Phase68: [checked compile-time pure calls, offline Go project conversion/verify, canonical Base64 and bounded module equivalence](docs/GENESIS-PHASE68-EVIDENCE.md).

Phase69: [bounded local Option/Result, Linux native Go project differential, canonical UTC calendar and module receipt replay](docs/GENESIS-PHASE69-EVIDENCE.md).

Phase70: [bounded lexical blocks, Go source-project import, signed SLEB/ZigZag and scoped checked-neg machine validation](docs/GENESIS-PHASE70-EVIDENCE.md).

Phase71: [safe optional dynamic local index, Kotlin source-only primitive import, HMAC-SHA256 and scoped L5 selected arithmetic](docs/GENESIS-PHASE71-EVIDENCE.md).

Phase72: [bounded guarded dynamic range, C# source-only primitive import and strict HTTP/1.1 framing](docs/GENESIS-PHASE72-EVIDENCE.md).

Phase73: [bounded direct scalar loans, explicit Swift import and pinned local read](docs/GENESIS-PHASE73-EVIDENCE.md). General lifetime/ABI, dependencies and GPU remain open.

Phase74: [shared scalar reborrows, explicit Zig import and pinned multi-file audit](docs/GENESIS-PHASE74-EVIDENCE.md).

Phase75: [scoped scalar loans, C++17 source import and local direct dependency edit planning/staging](docs/GENESIS-PHASE75-EVIDENCE.md).

Phase76: [selected branch-local loans, WAT source import and explicit new-project dependency activation](docs/GENESIS-PHASE76-EVIDENCE.md), dedicated ARM64 native CI.

Phase77: [Rust source project input, explicit numeric direct dependency resolution and native DUR-written CIB9](docs/GENESIS-PHASE77-EVIDENCE.md).
Phase78: [C11 source project import, pinned graph resolver and native DUR CIBA loops](docs/GENESIS-PHASE78-EVIDENCE.md).
Phase79: [Python project export/regeneration, independently pinned graph locks and practical Russian tutorial](docs/GENESIS-PHASE79-EVIDENCE.md).
Phase80: [Python interpreter Trinity, admitted package metadata and CIBB/CIAB](docs/GENESIS-PHASE80-EVIDENCE.md).
Phase81: [Python multi-file source import, registry metadata and CIBC](docs/GENESIS-PHASE81-EVIDENCE.md).
Phase82: [JavaScript project export/regeneration, numeric version SDK and CIBD](docs/GENESIS-PHASE82-EVIDENCE.md).

- [Genesis Phase83 experimental evidence](docs/GENESIS-PHASE83-EVIDENCE.md): editable TypeScript project Morph, native bounded CIBE and scoped verification.

- [Genesis Phase84 experimental evidence](docs/GENESIS-PHASE84-EVIDENCE.md): pinned TypeScript project source import, multiple static traits and bounded native CIBF.

- [Genesis Phase85 experimental evidence](docs/GENESIS-PHASE85-EVIDENCE.md): pinned JavaScript source projects, static trait defaults, bounded native CIG0 and L4 equivalence.

- [Genesis Phase86 experimental evidence](docs/GENESIS-PHASE86-EVIDENCE.md): C++17 project Morph, generic-static traits, native CIG1.

- [Genesis Phase87 experimental evidence](docs/GENESIS-PHASE87-EVIDENCE.md): explicit C++17 Trinity, generic receiver chains and native CIG2.

Phase88: [bounded C++17 multi-unit source import, branch-local loans, CIG3 and Studio](docs/GENESIS-PHASE88-EVIDENCE.md). Full general support and Stable gates remain pending.

Phase89: [bounded Kotlin/JVM projects, lexical scalar loans, CIG4 and Studio](docs/GENESIS-PHASE89-EVIDENCE.md). Full general support and Stable gates remain pending.
