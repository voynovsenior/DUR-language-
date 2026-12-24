# DURVEOX · DUR 3.0 Genesis — progress

Snapshot 2026-12-24 at 13:26 MSK. Experimental development stage, not a released Alpha 1 or Stable. Scope: the actual implemented Genesis profiles are narrower than the full language roadmap. Exact previous public `dev/dur-3.0-genesis` head `b8ead1798318f3a474ba80160456b7cc80ea61f5`; this working IR6 slice is isolated in `dev/dur-3.0-genesis-ir6` pending independent CI and the ongoing Mac preview gate. Main and 2.1.5 are unchanged by this work.

## Agents and scope

Six Astra 6.2 agents were used in parallel for this checkpoint: (1) Core/Shield + IR, (2) Morph/Trinity audit + exporters/recovery, (3) Turbo/platform audit + LLVM, (4) independent requirements audit and QA, (5) DUROS integrity and device research, (6) Eclipse APK prototype. Root integrated and independently ran verification. This records the actual assignment, not a claim that agents remain active after finishing.

## Implemented and tested

- Genesis IR1–6: checked i64 arithmetic, immutable locals, bounded acyclic calls, nested terminal conditions, signed div/rem, bitwise AND/OR/XOR/NOT. No full control-flow (loops/joins), type/memory/concurrency implementation in Genesis IR yet.
- Morph C/Rust/Python export, exact metadata recovery, restricted source-only C/Rust import; IR6 export/recovery included, source-only bitwise import remains unsupported. Live Morph/full project conversion absent.
- Sentinel exact narrow ARM64 object leaves: copy/constant, checked ADD/SUB/NEG/MUL, limited signed conditionals, direct guarded DIV/REM; source replay check. IR6 and arbitrary machine program not certified.
- Trinity finite differential execution; bounded VM, Shield static resource envelope, Time Machine recorded snapshots. Neither mathematical equivalence of arbitrary programs nor OS isolation.
- New IR6 final local CLI SHA256 `aae2fd0d373c26e9698d59a2f5a309ca87da565318881cad1476a1d4861760cf`: 70/70 focused Rust tests, strict Clippy, 1,661/1,661 independent acceptance, 52/52 prior Sentinel tests, 83/83 preview smoke, 78/78 package checks (48 extracted), 12 package unit tests. Exact sample result 11. Native x86-64 LLVM 859 observations (822 values and 37 expected traps), ARM64 Linux QEMU 8/8. Cross-generated Mach-O is not a native IR6 Mac run.
- All IR1–5 sample wires, 15 source exports, 10 metadata recoveries, and 15 LLVM target texts byte-identical to exact prior compiler. No performance claim: no new comparative benchmark was run.

## Independent acceptance and distribution

- Previous exact public branch full CI 647/647: [log](https://github.com/voynovsenior/DUR-language-/actions/runs/51558827720). IR6 full CI not yet confirmed.
- Apple Silicon native preview prior commit `7526cc7` successfully built: [Mac archive](https://github.com/voynovsenior/DUR-language-/actions/runs/51558425904), 62 tests, 73 smoke, 1,354 actual native LLVM calls, 38 unpacked checks. Not tested on user's M5, no signed/notarized DMG.
- `b8ead17` Linux archive with bundled Sentinel: [preview run](https://github.com/voynovsenior/DUR-language-/actions/runs/51558827582), 43 extracted checks. Corresponding Mac job previously cancelled in queue, rerun now pending. Keep this release candidate separate until native gate passes.
- Requested Windows installer, full cross-platform system support, IDE installers and stable release are not delivered. Legacy provider CI is not Genesis-native release evidence.

## Actual audit of all requirements

[Requirements 1–19](docs/GENESIS-REQUIREMENTS-AUDIT-RU.md) distinguishes working Genesis, existing legacy Next 2.1.5, partial and unimplemented. Further detailed [Core/Shield](docs/GENESIS-CORE-SHIELD-AUDIT.md), [Morph/Sentinel/Trinity/TM](docs/GENESIS-MORPH-TRINITY-AUDIT.md), [Turbo/platforms](docs/GENESIS-TURBO-PLATFORMS-AUDIT.md). The user supplied a full specification of 36 items; it is a roadmap, not a status declaration. DUROS 20–36 is a separate project; first actual local offline host integrity journal and signed Android test preview APK exist, no system images/emulator boot/hardware verification. Repo creation remains blocked by GitHub authentication. Source will be delivered separately; never flash without separate device-specific approval.

## Remaining priority

1. Verify native Mac candidate queued job, integrate tested IR6 without invalidating old wire/exports; run complete CI and native preview, then Windows x64 preview.
2. Expand type/ownership/effect and structured control-flow coverage while retaining explicit bounded semantics and real tests.
3. Extend Morph and independent proof templates, not full certification claims; advance Studio/DPM only with functioning integration, no placeholders.
4. DUROS separate repo and emulator/AOSP bring-up, Eclipse UX testing, before hardware. Report every two hours if background automation can verify meaningful progress. Do not equate any test count with complete stable acceptance.

## Windows preview work (13:35 MSK)

Dedicated branch `dev/dur-3.0-genesis-windows-preview`, not the Mac preview branch. Pinned native Windows x64 CI with Rust MSVC, portable ZIP containing `bin/dur-genesis.exe`, SHA-256 and exact PE AMD64 validation, independent extraction/verifier and native C/Rust/Python smoke. No Windows installer claimed. Source replay/Sentinel POSIX tooling is deliberately excluded from this Windows portable package pending port and native proof. Local Linux harness explicitly dev-test 106/106 actual checks; 18/18 structural/gate/packaging test groups including synthetic PE never executed; Actionlint passes. Windows native run and actual archive are pending. [Windows quickstart](docs/GENESIS-WINDOWS-PREVIEW-RU.md), [primary-source Rattle comparison](docs/GENESIS-SENTINEL-RATTLE-RESEARCH.md).
