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

## Реальные дополнения Phase66–69 (локальные экспериментальные профили)

- Core: ограниченный отдельный синтаксис структурированных `spawn`/`await` с реальными рабочими потоками и графом зависимостей; целочисленный terminal `match` с единственным вычислением scrutinee и ленивой выбранной веткой; checked `comptime` pure calls с результатом-константой; локальные explicit `Option<int|bool>` / `Result<int|bool,int|bool>`, bounded static/dynamic constructor и исчерпывающий terminal match. Не полноценные общие async/await, RAII или ABI aggregate.
- Morph: точная многомодульная конвертация закреплённого DUR-проекта в C11/Rust/Go, read-only регенерация и сравнение членов/байтов/хэшей, реальные offline native build. Экспорт поддерживаемых scalar IR во все 13 целевых форматов, импорт поддерживаемых ограниченных source-подмножеств 7 языков. Не произвольный перенос зависимостей или двусторонняя миграция.
- Trinity: фактическая Linux-native компиляция C/Rust/Go проекта из регенерированных подходящих модулей, сравнение заданных векторов с VM, намеренные wrong-binary controls; общий класс arithmetic trap и явный VM category, независимые pins, не математическое доказательство или sandbox.
- Sentinel: bounded L3 return/trap contracts, L4 whole-module equivalence same inventory/signatures with explicit domains, actual pinned Z3 and both original VMs, independent receipt replay; verified/failed/unknown/unsupported and receipt matched/mismatch remain distinct. Не общая математическая сертификация машинного кода.
- DPM: explicit independently pinned local package list audit/planning and atomic non-clobber publication, проверка источников/пакетов/бюджетов; ещё нет общего публичного dependency resolver/linker или vulnerability database.
- Std: actual native DUR canonical Base64/Base64URL and bounded Gregorian UTC calendar↔Unix seconds, strict text validation, checked add/diff; no locale/current clock/leap seconds.
- Studio: проверенные real packaged Linux UI для project Morph Go/C/Rust, exact verification, local dependency plan/audit, и typed Option/Result example with explicit VM check/run/IR, no automatic execution. Полный IDE/LSP/профилировщик и текущие Mac/Windows installers всё ещё квалифицируются отдельно.
- Первичная source branch и Windows preview fast-forwarded к Phase62 после exact CI; Phase63–68 — отдельные staged source checkpoints. Phase69 местная проверка не заменяет GitHub/native release gates. DUROS 20–36 отложены по указанию владельца, текущий фокус только Genesis.

## Дополнение Phase66–72 (25 декабря 2026)

Точный опубликованный Phase71:
[ea4b1d7](https://github.com/voynovsenior/DUR-language-/commit/ea4b1d778dcd0d825700cd36390124a70b85c546).
Phase72 локально квалифицирован отдельно; CI ещё должен подтвердить платформы. Никакая строка не отменяет ограничения основного аудита.

| Раздел | Новая реальная работа |
|---|---|
| Core | Ограниченный структурированный spawn/await; scalar match, чистые comptime-вызовы, локальные Option/Result, лексические блоки, безопасный array_get, guard-proved finite range. Не общая асинхронность и не произвольные динамические циклы. |
| Turbo | Измерения точной Phase71 на Linux x64, два checked-ядра и 112 млн вызовов: [данные и методика](benchmarks/GENESIS-PHASE71-CHECKED-PAIR-LINUX-X64.md). Не рейтинг языков, M5 не измерен. |
| Shield | Закреплённые локальные зависимости, проверка SHA-256 и явные ресурсные ограничения профиля. Полная OS sandbox и общий borrow checker ещё не реализованы в новом IR. |
| Morph | C/Rust/Go locked-project export; проверяемый импорт Go project; ограниченный импорт Kotlin и C# дополнительно к семи прежним языкам; 13 ограниченных экспортов. |
| Sentinel | Реальные независимые ARM64/x64 leaf-профили checked neg, conditional add/sub и checked shift composition. SMT-модульная эквивалентность и replay receipt, не произвольный машинный код. |
| Trinity | Локальные native C/Rust/Go project receipts, pinned tools; детерминированность Go исправлена реальным повтором сборок. Совпадение тестов не доказательство. |
| SDK/std | Base64, UTC, signed varint, HMAC-SHA256 и строгий HTTP frame parser; сетевой сервер и полноценная стандартная библиотека не готовы. |
| Studio | Реальный Linux Electron GUI для task flow, project Morph, status receipt, Option/Result, source import Go/Kotlin/C#; Phase72 194 Node и 21 packaging теста. |
| CI и выпуск | Главная ветка Genesis удерживается на прошедшей основные CI Phase65; поздние отдельные checkpoints и native provider CI не означают завершение Stable. Mac Studio Phase66 отказал, подготовлена проверяемая CI-поставка Node, потребуется подтверждение native runner. |
| DUROS | Сохранена отдельная Linux-first ветка; работа отложена по прямому указанию пользователя до основного DUR. |

[Phase70](GENESIS-PHASE70-EVIDENCE.md) · [Phase71](GENESIS-PHASE71-EVIDENCE.md) · [Phase72](GENESIS-PHASE72-EVIDENCE.md).

**Phase73:** оригинальный анализ владения перед lowering ограниченных прямых скалярных ref/mut ref; строгий Swift source-only (десятый ограниченный импорт); native pinned storage verification; независимые checked shift/subtraction L5. Точные локальные 370 Rust тестов, 23 внешних, 366 Sentinel, 198 Studio, 21 packaging, 8 independent gates; не общая память/ABI и не Stable. [Доказательства](GENESIS-PHASE73-EVIDENCE.md).

**Phase74:** ограниченное повторное заимствование shared ref, строгий Zig source-only (одиннадцатый ограниченный импорт), native DFA1 многофайловый аудит, независимый checked bitwise/shift L5. Локально 373 Rust +23 external,374 Sentinel,202 Studio+21 package и 8 независимых ворот пройдены; это не general proof или Stable. Phase72 реальные macOS ARM64 и Windows x64 установщики Studio прошли native CI, включая ранее падавший Mac Trinity. Phase73 CLI native девять тестов на обеих системах прошли, дальше отсутствовал Clippy; Phase74 явно устанавливает pinned Clippy, новый CI необходим. [Доказательства](GENESIS-PHASE74-EVIDENCE.md).

**Phase75:** bounded scoped scalar loans; C++17 source-only (двенадцатый ограниченный импорт); DPM read-only direct dependency edit plan и отдельный no-clobber dur.deps.next, исправленная реальная ошибка границы реестра; scoped checked multiply/shift L5, Studio C++ и DPM. Четыре пары loan/direct lower в byte-identical LLVM и объекты для x64 и двух ARM64 целей (12 сравнений), 648 actual native и 648 VM edge observations, не универсальная zero-cost гарантия. [Доказательства](GENESIS-PHASE75-EVIDENCE.md).

**Phase76:** оригинальный анализ branch-local scalar loans с единственным выбранным helper; WAT source-only завершает все 13 ограниченных исходных импортов и 13 экспортов, но не arbitrary programs. DPM активация проверенного direct proposal в отдельном новом проекте с исходным проектом и реестром неизменными. Локально 379 Rust,23 external,390 Sentinel,216 Studio+21 package и 9 independent gates. Отдельный native AArch64 GNU typed ABI/loan workflow добавлен, фактического результата этой новой CI пока нет. [Доказательства](GENESIS-PHASE76-EVIDENCE.md).

**Phase77:** реальный закреплённый Rust library source-project, ограниченный числовой подбор прямых версий из локального каталога, CIB9 — написанные на DUR обработка типизированных изменяемых локальных переменных и проверяемые деление/остаток. Исправлена проверка канонических путей импорта Go/Rust; 18 статических отказов без записи, два обычных прежних результата точны, две допустимые ссылки на родительский каталог разрешены, исходные проекты неизменны. Все восемь независимых ворот повторно пройдены на исправленном компиляторе, 222 Node +21 packaging, обе реальные GUI-проверки. Phase76 реальная Linux AArch64 CI: 648 нативных +648 VM наблюдений, не физический M5. [Доказательства](GENESIS-PHASE77-EVIDENCE.md).

**Phase78:** закреплённый многофайловый C11 library source-project с каноническим заголовком; реальный офлайн подбор ограниченного графа зависимостей без установки; написанный на DUR CIBA с ограниченным циклом while и точным учётом топлива; проверка конкретных форм signed remainder/shift. Все девять независимых ворот, 228 Studio +21 packaging и обе реальные GUI-проверки. Phase77 нативные CLI-установщики macOS ARM64/Windows x64 прошли CI; Linux AArch64 нативная проверка также пройдена. [Доказательства](GENESIS-PHASE78-EVIDENCE.md).

**Phase79:** редактируемый многофайловый экспорт Python и повторная проверка точного артефакта без запуска кода; явное сохранение и независимая повторная проверка внешнего графового lock; практическая глава Core на русском; ограниченная верификация signed quotient/remainder + add/sub. После повторного восстановления среды хеши всех трёх компиляторов совпали. Новые и исторические двенадцать независимых проверок прошли; локально 415 Sentinel, 228 Studio, 377 выбранных Rust +87 library +23 external; не полная формальная сертификация, native CI остаётся отдельно. [Доказательства](GENESIS-PHASE79-EVIDENCE.md).

**Phase80:** ограниченная проверка поведения собственного сгенерированного Python-проекта на выбранном локальном интерпретаторе Linux; метаданные исходников/манифеста/IR и проверяемые контрольные суммы пакетов; написанный на DUR CIBB с условными break/continue; 127 scoped arithmetic UNSAT. 12 независимых результатов без неожиданных расхождений, 417 Sentinel, 377 выбранных Rust +88 library +23 external, 230 Studio, обе реальные GUI-проверки. Phase77 реально опубликована в GitHub Releases (9 бинарных файлов Mac, Windows, Linux; проверены SHA-256). Полная математическая сертификация и Stable остаются впереди. [Доказательства](GENESIS-PHASE80-EVIDENCE.md).

**Phase81:** многофайловый Python source-only импорт с независимым манифестом и сохранением строго объявленных модулей; чтение метаданных из локального реестра по точному SHA-256 и повторная проверка; CIBC — написанные на DUR условные присваивания в ограниченном цикле. Существующие C/Go/Rust проектные импорты и Python Morph/Trinity сохранены. Локально 417 Sentinel, 232 Studio, 377 выбранных Rust +88 library +23 external, 13 независимых результатов без неожиданных расхождений. Stable не объявлен. [Доказательства](GENESIS-PHASE81-EVIDENCE.md).
