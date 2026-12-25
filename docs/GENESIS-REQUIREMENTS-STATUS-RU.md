# DUR 3.0 Genesis — фактический статус полного ТЗ

Снимок Phase65, дополнение к локально квалифицированному и опубликованному
[Phase64](https://github.com/voynovsenior/DUR-language-/commit/f4be85fda8af1b7664a28880a47eec09ab9eba93).
См. [PROGRESS.md](../PROGRESS.md) и фактические CI каждой ревизии. Это
отдельный новый актуальный аудит; [исторический](GENESIS-REQUIREMENTS-AUDIT-RU.md)
сохранён. Пункты 20–36 о DUROS отложены по приоритету владельца до дальнейшего
завершения DUR 3.0. Никакая строка ниже не означает Stable. Процент общей
готовности не вычисляется из количества узких тестов.

| ТЗ | Реально реализованный проверяемый профиль к Phase64 | Открытые границы |
|---|---|---|
| Core | Чистый checked i64/Bool IR8, функции и локальные значения, ленивые условия, ограниченные вложенные условия, скалярные мутации и литеральные циклы, неизменяемые локальные записи/массивы/кортежи/enum, явные один/два скалярных generic-параметра, пустые marker bounds, один/два явных статических scalar trait-метода, реальные 1–64 чистых VM-заданий на 1–8 OS workers | Общая типизация записей/enum/generics, полноценное владение/борrowing/RAII в новом IR, динамические traits, shared-state threads, async/await, channels/atomics, closures/macros/reflection/comptime/SIMD/hot reload |
| Turbo | Rust-компилятор использует проверяемый frontend и типизированный wire, LLVM IR и фактические объекты ARM64 Mach-O/ELF и x86_64 ELF; ряд сопоставлений native ABI, WASM WAT с actual compiler/engine | Общий HIR/MIR и оптимизатор, нативные ABI для всех типов и платформ, инкрементальная и параллельная компиляция, PGO/LTO/SIMD, независимая широкая производительность; чистые параллельные VM-задачи не параллельная компиляция |
| Shield | Статическая допустимость pure scalar, проверяемая арифметика, ограниченный fuel и логические слоты, ранний отказ по ресурсам; известные отдельные наследуемые проверки ownership/effects | Полная модель lifetimes/unsafe/утечки/гонки, реальная OS sandbox, RAM/threads/permissions, secret store, аудит зависимостей |
| Morph | Все 13 целевых текстовых экспортов для проверяемого scalar IR8 подтверждены реальными C/C++/Rust/Zig/Python/Java/Kotlin/Swift/JS/TS/Go/C#/Wasm toolchains; часть исходного импорта C/Rust/Python/Go/аннотированный JS/primitive Java/явный TS, точное .durir и отдельные metadata recovery, рабочий Studio Live Morph | Произвольные программы и двусторонняя миграция, библиотеки/deps/modules и исходные проекты всего языка, восстановление из произвольного машинного бинарника, двустороннее редактирование с полным AST, комментариями и ownership |
| Sentinel | Реальные независимые узкие машинные L5 профили ARM64/x86_64 (арифметика, битовые, охранные ветви, ordered traps), проверка исходного IR и SMT L3/L4 условной эквивалентности, явные границы и отношения аргументов, nonvacuity, чистые ациклические вызовы и eager locals, VM-контрпример и независимый replay | Генеральная верификация любого кода, memory aliasing/FFI/OS assumptions, оптимизатор и весь машинный код, сертификаты whole-program proof-carrying code/TCB; VERIFIED только в заявленной модели |
| Trinity | Реальное конечное сравнение нескольких native/export/VM маршрутов, отдельная команда с пользовательским набором векторов и явным SHA Node, actual Studio panel, mutation controls | Общее доказательство проектной эквивалентности и состояния всех реализаций, автоматический import/convert --verify для произвольных языков; finite tests не доказательство |
| Time Machine | Реальные пошаговые/обратные снимки bounded VM и native DUR-written typed graph traces | Общий нативный обратный отладчик, вся память/threads, интегрированный blockchain replay |
| DURchain/DVM | Детерминированная VM, отдельный local typed hash-chain and replay, проверяемые Ed25519/Merkle/целостность примеры в SDK | Производственная сеть/консенсус/P2P/кошельки/системные контракты и одинаковая consensus семантика всех платформ |
| AI/GPU | Native bounded CPU integer tensor ops, quantized inference, pinned local model, batch inference, polynomial autodiff/loss | Metal/CUDA/GPU, ONNX, LLM обучение/инференс, general float tensor platform |
| DPM | Канонические local V2/V3 manifest+lock, явные источники, hash-pinned verify, packages registry publish/verify/restore/inventory, no-clobber, actual read-only fmt-check по manifest | Полное разрешение зависимостей/публичный реестр/update/audit/lint, build cache инкрементальной компиляции и всех целей, унифицированный developer CLI |
| Std library | Отдельные native checked primitives math, bytes, sorted collections, bounded FIFO, UTF-8/JSON string, DTR1 tagged fields & canonical JSON bridge; наследуемая библиотека шире | Полный std.io/fs/net/http/time/memory/thread/async/process/GPU/AI API нового языка, стабильный ABI, профили platform |
| Studio | Действительный packaged Linux GUI с редактором, live typed diagnostics, search/goto/bracket/indent, project registry/docs/inventory/pins, IR/LLVM, Live Morph всех 13 экспортов, часть source import, Sentinel/Shield, native Trinity, Time Machine, реальные checked examples и fmt-check | Профессиональный полный LSP/refactor/debugger, Git/terminal, профилировщик/память/GUI designer, полная IDE, версии и native platform qualification каждой ревизии |
| Platforms | Проверенный более ранний Phase50 native Mac ARM64 и Win x64 dev-preview installers/ZIP и provider gates, Linux x64 real native, ARM64 cross+Linux QEMU/provider | Не заявлено native пользователя M5 для поздних стадий, полноценные Win ARM64/macOS x64/Linux targets, Android/iOS/Bare metal/DUROS, подписи/notarization |
| Self-host | Реальные native DUR-written bounded lexer/parser/typed bytecode helpers, replay and conservative resource graph evidence | Полностью самокомпилируемый DUR, reproducible multi-stage compiler bootstrap и проверка его результата |
| Tests | Реальная Rust unit/integration/negative, strict Clippy, native multi-language differential and mutations, separate exact historical compatibility and proof lanes, real GUI smoke and provider CI | Длительный полный fuzz/property campaign, general memory/races/optimizer validation, complete acceptance всех platform/release |
| Docs | Поэтапные ADR/spec/evidence, practical tested [русскоязычная глава](../book/GENESIS-RU.md), реальные примеры и PROGRESS | Полный стабильный ref и учебник RU/EN для всех конструкций, исчерпывающая migration guide и документация всей экосистемы |
| Release | Экспериментальные development checkpoints и verified pre-release Phase50 | Alpha milestone criteria по всему ТЗ ещё не закрыты; Beta/RC/Stable не готовы |
| Distribution | [Phase50 verified GitHub Release](https://github.com/voynovsenior/DUR-language-/releases/tag/genesis-v3.0.0-dev-phase50) actual six assets, checksum receipts, local source branches later | Полный комплект актуальных подписанных native installers всех целей, источник/Rust bootstrap и version migration, CI поздних фаз |
| Reporting | Exact commit/PROGRESS/evidence, actual native and CI status with failure tracing, scheduled hourly real screenshot updates | Не считать число независимых observation общим процентом готовности или независимым формальным аудитом всей системы |

## Критерий ближайшей реальной пользы

Следующий шаг — расширение проверенного рабочего профиля, а не переименование
ограниченного preview в готовый язык: явная конвертация локального
закреплённого проекта, неизменяемые IR cache/restore, независимые зависимые
задачи и явные контракты bounded module. Эти Phase65 работы учитываются
только после точных нативных тестов и интеграции.

**Локальное дополнение Phase65:** реальные 1–64 задачи с зависимостями и отменой зависимых при ошибке; многомодульный locked project export в C/Rust с Make/Cargo и проверяемым происхождением; неизменяемый IR cache/restore; контракты полного ограниченного модуля; 313/313 Sentinel, 5 235 native/VM сравнений Morph без неожиданных расхождений. Общая готовность остаётся открытой; [точные доказательства и ограничения](GENESIS-PHASE65-EVIDENCE.md).
