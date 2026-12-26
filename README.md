# DUR Language

> A C-inspired, security-first systems language for DUROS and DURchain.

**Open source · Rust implementation · Experimental alpha**

DUR aims to combine explicit ownership, static typing and capability-based security with familiar C-style syntax.

```c
int main() {
    int a = 6;
    int b = 7;
    return a * b;
}
```

## Genesis development preview

The separately qualified Genesis branch is experimental. It does not replace
DUR 2.1.5 readiness or claim full ownership, async/concurrency or arbitrary
machine-code certification. See the [live development ledger](PROGRESS.md)
and [release roadmap](ROADMAP.md).

Verified Phase50 native Studio preview installer artifacts (requires access to
GitHub Actions): [macOS ARM64 DMG](https://github.com/voynovsenior/DUR-language-/actions/runs/51768634954/artifacts/17842955827)
and [Windows x64 EXE](https://github.com/voynovsenior/DUR-language-/actions/runs/51768634954/artifacts/17841328911).
Actual installed CLI and Studio GUI smoke passed on native CI runners. These
are ad-hoc/unsigned dev previews, not notarized or publisher-signed releases;
later development branches remain separately qualified.

## Documentation
- [Language reference](specifications/LANGUAGE.md)
- [Grammar draft](specifications/GRAMMAR.ebnf)
- [Memory and security model](specifications/SECURITY-MODEL.md)
- [DVM and compiler architecture](specifications/COMPILER.md)
- [DUR Book](book/README.md)
- [Roadmap](ROADMAP.md)
- [Codex instructions](AGENTS.md)
- [License](LICENSE)

## DUR 3.0 Genesis — experimental IR1 / IR2 / IR3 / IR4 / IR5 / IR6 / IR7 and explicit IR8

Separate explicit `dur-genesis typed` IR8 accepts checked i64 and Bool scalars, typed locals/calls/returns and guarded conditions, with C/Rust/Python/Go export and distinct LLVM ABI. Existing IR1–7 remain the default. [Typed contract](docs/adr/0249-genesis-explicit-typed-scalar-profile.md) · [Phase23 evidence](docs/GENESIS-PHASE23-EVIDENCE.md).

Typed local projects opt in via `dur-genesis typed new DIR` and `typed project lock/check/build/run/test DIR`; versioned typed lock and manifest prevent silent legacy fallback. Studio now offers explicit typed Run/Check as well as typed Morph. [DPM ADR](docs/adr/0250-genesis-typed-project-profile.md) · [Bounded typed Bool L4 checker](tools/genesis/sentinel/proof-l4-ir8-bool.md).

Typed Morph now reconstructs exact C/Rust/Python/Go exports with canonical IR8 metadata and can independently import a limited C11 Boolean or Rust Bool/i64 source fragment. Studio DPM project panel explicitly selects legacy or typed profiles. [ADR 0251](docs/adr/0251-genesis-typed-source-and-metadata-import.md).

IR8 now admits terminal short-circuit Boolean returns and retains the original wire format. Pure finite Bool terminal trees are independently checked for return equivalence, not machine certification. [ADR 0252](docs/adr/0252-genesis-terminal-lazy-bool-returns.md).

Typed IR8 now supports narrowly bounded source import in C, Rust, Python and Go and one explicit Bool/i64 specialization per generic template. Studio offers an explicit read-only typed source/metadata import panel. [ADR 0253](docs/adr/0253-genesis-typed-scalar-specialization-and-imports.md).

Phase28 extends explicit typed templates to both Bool and i64 selections, restricted annotated Python integer import, and Studio read-only IR8/LLVM inspection. [ADR 0254](docs/adr/0254-genesis-multiple-scalar-instances-and-python-i64.md).

Phase29 permits explicitly concrete nested generic calls, strictly bounded Go `int64`/Bool source import, finite pure Bool call-graph L4 comparison and no-clobber Studio IR8/LLVM Save As. [ADR 0255](docs/adr/0255-genesis-concrete-nested-generics-go-i64-and-call-proof.md).

Phase30 adds explicit locked typed multi-source projects, restricted signed-integer C/Rust imports, IR8 signed-integer neutral identities proof, and Studio navigation from actual IR8 spans to the current source snapshot. [ADR 0256](docs/adr/0256-genesis-typed-multi-source-and-i64-imports.md).

Phase31 adds explicitly declared immutable local scalar tuples, checked static division/remainder/shifts for Go and Rust imports, and real typed DPM lock inventory in the CLI and Studio. [ADR 0257](docs/adr/0257-genesis-immutable-tuples-static-operations-inventory.md).
Phase32 adds bounded nested immutable tuple projections, Go/Rust immutable local i64 admission witnesses, opt-in typed L4 closed constant equivalence and exact selected typed i64 ARM64 Mach-O L5 leaves, plus verified read-only DPM source preview. [ADR 0258](docs/adr/0258-genesis-nested-tuples-local-witnesses-machine-leaves.md), [evidence](docs/GENESIS-PHASE32-EVIDENCE.md).
Phase33 adds explicit immutable local scalar records, narrow C local i64 admission witnesses, selected typed i64 x86-64 System V ELF L5 leaves, and an exact read-only SHA-bound source/editor comparison. [ADR 0259](docs/adr/0259-genesis-local-records-c-witnesses-elf-diff.md), [evidence](docs/GENESIS-PHASE33-EVIDENCE.md).
Phase34 adds fixed immutable scalar arrays, safe Python checked local witnesses, externally pinned typed project verification/execution, direct checked ARM64/x86 machine leaves, and explicit Studio first-lock creation. [ADR 0260](docs/adr/0260-genesis-local-arrays-python-checked-ops-pinned-dpm.md), [evidence](docs/GENESIS-PHASE34-EVIDENCE.md).
Phase35 adds explicit mutable scalar root locals with linear SSA-like lowering, source-only Python immutable tuple projections, pinned portable DURPKG1, ordered local L4 equivalence, and Studio independent SHA/budget verification. [ADR 0261](docs/adr/0261-genesis-linear-mutation-python-tuples-portable-packages.md), [evidence](docs/GENESIS-PHASE35-EVIDENCE.md).
Phase36 adds bounded scalar conditional joins, static Rust array source import, local typed DURchain replay, VM Time Machine trace navigation, and a separate pinned Z3 solver-relative equivalence profile. [ADR 0262](docs/adr/0262-genesis-bounded-joins-rust-arrays-local-chain-smt-time.md), [evidence](docs/GENESIS-PHASE36-EVIDENCE.md).

Phase37 adds bounded literal scalar ranges, restricted Rust mutable-local import, a genuine bounded DUR-written native lexer, solver-relative pure terminal trees, and opt-in live Studio diagnostics. [ADR 0263](docs/adr/0263-genesis-bounded-ranges-rust-mutation-selfhost-diagnostics.md), [self-host lexer](docs/GENESIS-SELFHOST-LEXER.md), [evidence](docs/GENESIS-PHASE37-EVIDENCE.md).

Phase38 adds bounded sequential scalar joins, restricted Go mutable-local import, actual DUR CPU integer vector and matrix functions, independently normalized total-local solver checks, and Studio Find. [ADR 0264](docs/adr/0264-genesis-sequential-joins-go-mutation-cpu-tensor-find.md), [evidence](docs/GENESIS-PHASE38-EVIDENCE.md).

Phase39 adds bounded local fieldless enums and terminal match, restricted Rust conditional scalar source import, verified typed project documentation, a genuine DUR return parser, branchless total-local solver checks and Studio project docs. [Evidence](docs/GENESIS-PHASE39-EVIDENCE.md).

This development branch starts from DUR 2.1.5-dev without replacing its VM, compiler or release labels. [Genesis roadmap and limits (Russian)](docs/DUR-3.0-GENESIS-RU.md) · [First checkpoint evidence](docs/GENESIS-FIRST-SLICE-EVIDENCE.md). IR1 admits checked signed `int64`, parameters/constants and `+`, `-`, `*`, unary `-` in one return expression per function. IR2 adds immutable signed-integer locals and bounded acyclic direct calls. IR3 adds one terminal lazy conditional and six signed comparisons. IR4 adds nested terminal conditional trees (up to 16 levels); immutable locals remain restricted to the root prefix. IR5 adds checked signed division and remainder; the reference VM distinguishes zero divisor from overflow. IR6 adds `&`, `|`, `^`, `~` on signed 64-bit bit patterns. IR7 adds checked signed `<<` / `>>` with counts 0–63, left representability check and arithmetic right shift, distinct invalid-shift VM trap. [ADR 0244](docs/adr/0244-genesis-ir7-checked-signed-shifts.md). Terminal conditions now admit short-circuit boolean combinations of signed comparisons (AND, OR, NOT) and explicit true/false literals lowered into the same bounded tree; no new wire format. [ADR 0246](docs/adr/0246-genesis-terminal-boolean-literals.md). [ADR 0245](docs/adr/0245-genesis-short-circuit-terminal-conditions.md). A bounded one-unconstrained-type-parameter i64 specialization now rechecks original and concrete AST; no general generics. [ADR 0248](docs/adr/0248-genesis-single-scalar-specialization.md). All profiles reject unsupported constructs. [IR2 evidence](docs/GENESIS-IR2-EVIDENCE.md) · [IR3 evidence](docs/GENESIS-IR3-EVIDENCE.md) · [IR4 evidence](docs/GENESIS-IR4-EVIDENCE.md) · [IR5 evidence](docs/GENESIS-IR5-EVIDENCE.md).

```sh
cargo build --locked --bin dur-genesis --bin dur
./target/debug/dur-genesis --version
./target/debug/dur-genesis ir examples/genesis/morph_demo.dur --out demo.durir
./target/debug/dur-genesis convert demo.durir --to c --out demo.c
./target/debug/dur convert examples/genesis/morph_demo.dur --to rust --out demo.rs
cc -std=c11 demo.c -o demo-c && ./demo-c
rustc --edition 2021 demo.rs -o demo-rs && ./demo-rs
./target/debug/dur-genesis llvm examples/genesis/morph_demo.dur --target arm64-macos --out demo.ll
```

Both IR1 example exports print `42`. The [IR2 calls example](examples/genesis/calls_demo.dur) prints `49` and [IR3 branch example](examples/genesis/branch_demo.dur) prints `42`; conditionally untaken operations are not executed. Use `dur-genesis check` and `capabilities` to inspect admission and implemented scope. [Trinity differential checks](tools/genesis/TRINITY.md) compare tested inputs and reject demonstrated mismatches; [Sentinel](tools/genesis/sentinel/README.md) independently verifies only an intentionally narrow ARM64 leaf-instruction subset (copy/constant and direct checked ADD/SUB/NEG/MUL patterns, four direct signed conditionals, exact 48-byte/52-byte direct checked IR5 DIV/REM templates, four exact 16-byte direct IR6 bitwise leaf templates, a separate bounded 1–3 input, 2–8 operation IR6 composition truth-table profile, and two exact IR7 checked signed shift templates of 44 and 36 bytes). Anything outside the model is **unverified**, not certified. Apple Silicon object generation on Linux is not a native M5 run. For a source-bound result replay the exact source through the trusted local compiler with `verify_source.py`; that replay is not an independent proof of the frontend. The machine proof covers a single inspected relocatable Mach-O leaf under the documented ABI, not linked programs, arbitrary IR5/IR6 expressions, IR4 trees or arbitrary IR7 shift expressions. [IR7 shift proof](tools/genesis/sentinel/proof-shifts.md). [DIV/REM proof audit](tools/genesis/sentinel/proof-divrem.md). A separate [Sentinel inventory](tools/genesis/sentinel/README.md) lists verified and unverified functions for one source replay without whole-module certification. [L4 neutral identity checker](tools/genesis/sentinel/proof-l4-neutral-identities.md) independently proves selected straight-line expressions under returned-value/first-trap semantics (fuel and trace excluded). [Go export](docs/GENESIS-MORPH-GO-RU.md) covers the same bounded IR1–7 and checked arithmetic, with no Go importer. [Bounded Rust/Python literal shift import](docs/GENESIS-FOREIGN-LITERAL-SHIFTS-RU.md) emits actual IR7 only for proved-safe operands. General source import, bidirectional project-wide Live Morph, full Sentinel, OS-isolating Shield, AI, Studio 3.0 and complete DURchain remain roadmap goals. [Live Morph preview](docs/STUDIO-LIVE-MORPH.md) implements a restricted read-only CLI-backed editor panel; real Linux headless Electron renderer/IPC smoke passed with bundled release binaries; native Windows x64 and macOS ARM64 Studio previews passed extracted-app CI at the exact previous stage; current packaging remains CI-gated, not notarized or publisher-signed. [Separate preview packaging](docs/STUDIO-GENESIS-PREVIEW-PACKAGING.md).

### Morph reverse recovery (metadata-backed)

[Recovery evidence](docs/GENESIS-MORPH-RECOVERY-EVIDENCE.md). Keep a canonical `.durir` alongside a generated C11/Rust source file. `dur-genesis recover FILE.durir --out restored.dur` rebuilds readable checked DUR, and `dur-genesis import generated.c --from c --ir FILE.durir --out restored.dur` additionally requires exact regenerable target bytes. Any modified C/Rust source is refused; this is not universal import. `dur-genesis convert restored.dur --to python --out restored.py` emits an independently runnable Python 3 translation with explicit i64 checks. No target code executes during import.

### Morph source import, VM and Time Machine (experimental)

Unlike canonical recovery, `import-source` parses a bounded C/Rust/Python scalar source fragment directly, including source edits, without `.durir`. It does not execute the source or import arbitrary foreign projects. C equivalence is limited to defined signed arithmetic; checked DUR traps on overflow. Rust admits explicitly checked arithmetic, not arbitrary build-profile-dependent arithmetic. IR6 signed bitwise source expressions are admitted for C `& | ^ ~` and Rust `& | ^ !` under the exact bounded grammar; C signed i32 literals and promotion are tracked. Python source import admits only annotated pure i64 bitwise functions, immutable locals, earlier calls and terminal comparisons; arbitrary Python precision/arithmetic is not silently translated. [IR6 import/template contract](docs/adr/0241-genesis-ir6-morph-sentinel.md) · [Python and composed proof](docs/adr/0242-genesis-python-source-and-bitwise-proof.md). See [source import contract](docs/adr/0237-genesis-morph-source-import.md), [independent acceptance](docs/DUR-GENESIS-SOURCE-IMPORT-QA.md) and [Phase 6 evidence](docs/GENESIS-SOURCE-IMPORT-EVIDENCE.md).

```sh
./target/debug/dur-genesis import-source examples/genesis/import/square.c --from c --out from-c.dur
./target/debug/dur-genesis import-source examples/genesis/import/square.rs --from rust --out from-rust.dur
./target/debug/dur-genesis import-source examples/genesis/import/mask.py --from python --out from-python.dur
./target/debug/dur-genesis run from-rust.dur --function square --arg 7 --trace 20 --out trace.json
python3 tools/genesis/time_machine.py show trace.json --at 0
./target/debug/dur-genesis shield from-rust.dur --function square --budget 10
```

The reference executor returns `49` and bounded snapshots; Time Machine browses recorded snapshots, not the live native process. The Shield plan bounds pure-scalar resources and is not an OS sandbox. [Reference executor contract](docs/adr/0236-genesis-reference-executor.md).

### DPM local project (experimental)

```sh
./target/debug/dur-genesis new alpha
./target/debug/dur-genesis project lock alpha
./target/debug/dur-genesis project check alpha
./target/debug/dur-genesis project build alpha
./target/debug/dur-genesis project run alpha
```

Real single-entry project, SHA-256 lock over exact manifest/source/canonical IR, exclusive artifact `project.durir`, bounded VM result 42. The `dur new` and `dur project` aliases work without changing historical build/run commands. Stale or missing locks refuse execution; no automatic overwrite. This is not a dependency-linking compiler. [Project quickstart](docs/GENESIS-DPM-LOCAL-PROJECT-RU.md). A separate [local pinned dependency adapter](docs/GENESIS-DPM-OFFLINE-DEPS-RU.md) uses the existing offline resolver to produce/verify a canonical envelope without network or code execution. It does not install/link dependencies. [ADR 0243](docs/adr/0243-genesis-local-project-and-dependencies.md).

### Native development preview

The branch-specific [Genesis native preview workflow](.github/workflows/genesis-preview.yml) builds and checks release-mode CLI ZIP artifacts on Apple Silicon and Linux x64; it does not publish releases or certify the machine code. See [Russian quickstart](docs/GENESIS-QUICKSTART-RU.md) and [preview CI contract](docs/GENESIS-PREVIEW-CI.md). An artifact is available only after the actual native job succeeds.

The dedicated [Windows x64 development preview workflow](.github/workflows/genesis-windows-preview.yml) runs only on its separate staging branch and verifies the native portable CLI after extraction. [Windows quickstart](docs/GENESIS-WINDOWS-PREVIEW-RU.md). A Windows artifact is not a verified installer or a Sentinel machine-code proof; wait for its actual CI result. [Sentinel/Rattle research comparison](docs/GENESIS-SENTINEL-RATTLE-RESEARCH.md).

[Native Linux IR6 benchmark with C++, Rust, Zig](docs/benchmarks/GENESIS-IR6-BITWISE-LINUX-X64.md) (one pure function, no general speed ranking).

## Try the existing alpha
```sh
cargo test
cargo run --bin durc -- examples/main.dur
```
Expected output: 42. The existing Rust implementation is a small interpreter, not a complete compiler. Most documented features are proposed, not implemented. No security audit has been completed.

## DUR Studio · графический редактор

[Инструкция по установке](docs/DUR-STUDIO-RU.md).

[Открыть GitHub Releases](https://github.com/voynovsenior/DUR-language-/releases) → **Assets**.
Для Mac с Apple Silicon (M1–M5) нужен ZIP `macOS-arm64`, для Mac с Intel — `macOS-x64`, для Windows на Intel/AMD — `Windows-x64`. Распакуйте архив целиком и откройте **DUR Studio.app** или **DUR Studio.exe**. Не отделяйте EXE от остальных распакованных файлов. Rust и Node.js устанавливать не нужно.

В редакторе можно открыть папку проекта и файлы `.dur`, переключаться между вкладками, сохранять код и запускать его из редактора. Чтобы проверить поставку, откройте `example/hello.dur` и нажмите **Запустить**: в консоли должно появиться число `42`.

DUR Studio поставляется с байт-кодовым компилятором для текущего подмножества DUR: это не полный компилятор языка или аналог всех возможностей PyCharm. Альфа-сборки не нотарифицированы Apple и не подписаны издательским сертификатом Windows; на некоторых компьютерах политика безопасности может блокировать запуск.

## DUR Next · экспериментальный нативный компилятор

[Установка и команды](docs/DUR-NEXT-RU.md) · [Что именно реализовано](docs/adr/0004-dur-next-native-slice.md) · [Пример пакетного расчёта](examples/ledger_batch.dur).

DUR Next добавляет отдельную команду `dur-next`. Она использует установленный Rust для создания нативного исполняемого файла. Исходная байт-кодовая команда `dur` и DUR Studio не заменены.

## Build 3 · хост-библиотеки DUR Next

[Руководство на русском](docs/DUR-BUILD3-RU.md) · [Модель разрешений и типов](docs/adr/0005-build3-host-capabilities.md). Появились неизменяемые байтовые буферы и строки, JSON, SHA‑256, проверка Ed25519, ограниченные файловые и TCP-вызовы. Эта сборка не заменяет DUR Studio и не является библиотекой обучения моделей или блокчейн-узлом.

## DUR Next 1.3.0 Preview

[Русское руководство](docs/DUR-1.3-RU.md) · [Решения языка и границы поддержки](docs/adr/0006-dur-1.3-preview.md) · [Многофайловый пример](examples/project13.dur).

Добавлены импорты локального проекта, конечный float64, неизменяемые векторы целых, двоичный кодек i64 и машиночитаемая диагностика. Это предварительный выпуск, не заявление о полноте спецификации DUR.

## Работа к DUR 1.4

[Руководство по 1.4-dev](docs/DUR-1.4-READINESS-RU.md) · [ADR об обобщённых функциях и результатах](docs/adr/0007-generic-functions-and-results.md) · [Критерии стабильного выпуска](docs/stability-gates.json).

Ветка разработки добавляет узкую реализацию обобщённых функций, обрабатываемые результаты для нескольких операций и локальные проекты с dur.project. Она не устанавливает стабильную спецификацию 1.4.0 и не публикует тег. Проверьте критерии командой python3 tools/release/stability.py --require-stable.

## Работа к DUR 1.4.1

[Руководство по 1.4.1-dev](docs/DUR-1.4.1-READINESS-RU.md) · [Пример владения и трейта](examples/ownership141.dur) · [Ограничения профиля](docs/adr/0008-owned-bytes-and-marker-traits.md).

Узкий профиль OwnBytes проверяет конфликты заимствований через Rust, а обобщения поддерживают явные маркерные ограничения. Настоящая проверка идёт в CLI check для программ, использующих владение. Это работа в ветке разработки: стабильный выпуск закрыт до подтверждения всех критериев.

## Работа к DUR 2.1.4

[Руководство по 2.1.4-dev](docs/DUR-2.1.4-READINESS-RU.md) · [Протокол измерения скорости](tools/perf/README.md) · [Релизные критерии 2.1.4](docs/stability-gates-2.1.4.json).

Готовность проверяется командой `python3 tools/release/stability.py --candidate 2.1.4 --require-stable`. Проход отдельных тестов или наличие ZIP-артефактов разработки не означает готовность стабильного языка.

Genesis Phase40 local preview: immutable scalar enum payloads; checked Go conditional updates; explicit pinned package VM execution; shared DUR lexical pipeline; narrow x86_64 machine comparison checking. [Reproducible scope and evidence](docs/GENESIS-PHASE40-EVIDENCE.md).

Genesis Phase41 local preview: dynamic scalar enum selection, checked Python writes, sorted-collection library, DUR-written constant IR, ARM64 machine comparison and editor go-to. [Evidence](docs/GENESIS-PHASE41-EVIDENCE.md).

Genesis Phase42 local preview: checked C mutation, signed integer math, DUR-written CIB1 bytecode, x86-64 Boolean ABI checks and bracket navigation. [Evidence](docs/GENESIS-PHASE42-EVIDENCE.md).

Genesis Phase43 local preview: conditional Python Morph, unified scoped Sentinel report, DVI1 integer wire, native DUR immutable bindings and multiline Studio indentation. [Evidence](docs/GENESIS-PHASE43-EVIDENCE.md).

Genesis Phase44 local preview: actual Shield slot-budget admission and VM monitor; C conditional writes, sorted table, typed returns and ARM64 Boolean machine verification. [Evidence](docs/GENESIS-PHASE44-EVIDENCE.md).

Genesis Phase45 local preview: checked Python literal ranges, pinned package/project logical resource budget, scoped L4 reports, native typed binding and actual Sentinel viewer. [Evidence](docs/GENESIS-PHASE45-EVIDENCE.md).

Genesis Phase46 local preview: actual pinned native object CLI, Go typed literal ranges, integrity SDK, CIB2, scoped Sentinel receipts and actual Shield panel. [Evidence](docs/GENESIS-PHASE46-EVIDENCE.md).

Genesis Phase58 preview: checked Zig 0.14 export, native Trinity Studio panel, multivariate integer polynomial gradient, deterministic graph resource admission and narrow ordered machine-code proof. [Evidence](docs/GENESIS-PHASE58-EVIDENCE.md). The [Phase50 verified experimental prerelease](https://github.com/voynovsenior/DUR-language-/releases/tag/genesis-v3.0.0-dev-phase50) offers Mac ARM64 and Windows x64 compiler/Studio installers; it is not Stable.

Genesis Phase59 preview: typed Kotlin/JVM export, corrected standalone JavaScript path identity, native checked polynomial squared loss and SHA-256-bound graph admission evidence, affine machine-code profile. [Evidence](docs/GENESIS-PHASE59-EVIDENCE.md). No full language/stable release claim.

Genesis Phase60 preview: two independent explicitly specialized scalar type parameters, C#/.NET checked export, native bounded FIFO, and conditional Sentinel L3/L4 checks. [Evidence](docs/GENESIS-PHASE60-EVIDENCE.md). No full language/stable release claim.

Genesis Phase61 preview: annotated checked JavaScript source-only import, direct scalar empty marker trait bounds, native strict UTF-8/JSON string quoting and independently replayed conditional proof receipts. [Evidence](docs/GENESIS-PHASE61-EVIDENCE.md). No full language/stable release claim.

Genesis Phase62 preview: restricted Java source-only import, actual explicit pure static scalar trait method dispatch, native DTR1 tagged record, and conditional proofs across bounded pure calls. [Evidence](docs/GENESIS-PHASE62-EVIDENCE.md). No full language/stable release claim.

Genesis Phase63 preview: all **13 requested editable checked scalar target exports** now implemented and exercised including genuine Swift 6.2.3. Also two direct pure static methods, canonical tagged JSON bridge and conditional first-trap eager-local proofs. [Evidence](docs/GENESIS-PHASE63-EVIDENCE.md). This is not arbitrary project conversion or a complete import matrix.

Genesis Phase64 preview: actual bounded independent pure VM jobs on up to eight scoped host threads, restricted TypeScript source-only import, actual non-writing DPM fmt-check, and conditional relational preconditions. [Evidence](docs/GENESIS-PHASE64-EVIDENCE.md). No general async or language-wide race freedom claim.

Phase65 checkpoint: [locked multi-source C/Rust project Morph, task DAG, cache and module contracts](docs/GENESIS-PHASE65-EVIDENCE.md). [Full brief status in Russian](docs/GENESIS-REQUIREMENTS-STATUS-RU.md).

Phase66: [structured async source, exact Morph project verification, pinned local dependency audit and Sentinel receipt recheck](docs/GENESIS-PHASE66-EVIDENCE.md).

Phase67: [native project Trinity, scalar match, dependency planning and Sentinel outcome contracts](docs/GENESIS-PHASE67-EVIDENCE.md).

Phase68: [checked comptime, Go project Morph, Base64 and bounded module equivalence](docs/GENESIS-PHASE68-EVIDENCE.md).

Phase69: [local standard sums, Go native project Trinity, UTC calendar and independent module receipt replay](docs/GENESIS-PHASE69-EVIDENCE.md).

Phase70: [lexical blocks, pinned Go source-project import, native signed varint and checked-neg L5](docs/GENESIS-PHASE70-EVIDENCE.md).

Phase71: [checked array_get, bounded Kotlin source import, native HMAC-SHA256 and selected conditional machine validation](docs/GENESIS-PHASE71-EVIDENCE.md).

Phase72: [guard-proved finite dynamic range, bounded C# source-only import and native HTTP frame parser](docs/GENESIS-PHASE72-EVIDENCE.md). [Measured Phase71 checked kernel benchmarks](docs/benchmarks/GENESIS-PHASE71-CHECKED-PAIR-LINUX-X64.md).

Phase73: [checked direct local scalar loans, restricted Swift source import and pinned storage reads](docs/GENESIS-PHASE73-EVIDENCE.md). Experimental; not full lifetimes or arbitrary source migration.

Phase74: [checked shared scalar reborrows, bounded Zig source import and read-only pinned file-set audit](docs/GENESIS-PHASE74-EVIDENCE.md).

Phase75: [checked scoped scalar loans, bounded C++17 source import and independently pinned dependency intent](docs/GENESIS-PHASE75-EVIDENCE.md), no active dependency replacement.

Phase76: [terminal branch-local scalar loans, WAT source import and pinned new-project dependency activation](docs/GENESIS-PHASE76-EVIDENCE.md). All 13 requested bounded source routes are now present; arbitrary project translation is not claimed.

Phase77: [pinned Rust source projects, bounded offline version resolution and native DUR CIB9 mutable bytecode](docs/GENESIS-PHASE77-EVIDENCE.md).
Phase78: [pinned C11 source projects, offline dependency graph, and DUR-written metered while](docs/GENESIS-PHASE78-EVIDENCE.md).
Phase79: [editable Python project Morph, external graph lock lifecycle and Russian Core tutorial](docs/GENESIS-PHASE79-EVIDENCE.md).
Phase80: [pinned Python interpreter Trinity, canonical package metadata and native DUR branch control](docs/GENESIS-PHASE80-EVIDENCE.md).
Phase81: [bounded Python source project import, pinned local registry metadata and DUR-native CIBC branch joins](docs/GENESIS-PHASE81-EVIDENCE.md).
Phase82: [checked JavaScript ESM project Morph, numeric version SDK and DUR-native CIBD](docs/GENESIS-PHASE82-EVIDENCE.md).

- [Genesis Phase83 experimental evidence](docs/GENESIS-PHASE83-EVIDENCE.md): editable TypeScript project Morph, native bounded CIBE and scoped verification.

- [Genesis Phase84 experimental evidence](docs/GENESIS-PHASE84-EVIDENCE.md): pinned TypeScript project source import, multiple static traits and bounded native CIBF.

- [Genesis Phase85 experimental evidence](docs/GENESIS-PHASE85-EVIDENCE.md): pinned JavaScript source projects, static trait defaults, bounded native CIG0 and L4 equivalence.

- [Genesis Phase86 experimental evidence](docs/GENESIS-PHASE86-EVIDENCE.md): C++17 project Morph, generic-static traits, native CIG1.

- [Genesis Phase87 experimental evidence](docs/GENESIS-PHASE87-EVIDENCE.md): explicit C++17 Trinity, generic receiver chains and native CIG2.

- [Genesis Phase88 experimental evidence](docs/GENESIS-PHASE88-EVIDENCE.md): C++17 source projects, nonterminal loans and native CIG3.

- [Genesis Phase89 experimental evidence](docs/GENESIS-PHASE89-EVIDENCE.md): Kotlin/JVM project export, lexical shadowing and native CIG4.
