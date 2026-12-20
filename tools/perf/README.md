# DUR: воспроизводимый протокол замеров (профиль CLI)

Требуется Python ≥3.8, готовый `dur-next` и `rustc` в PATH (сборка примеров). Выполняется реальный CLI без разрешений на сеть или хранилище; зависимости измеряемых числовых примеров не скачиваются. Из корня репозитория:

```sh
cargo build --locked --offline --release --bin dur-next
python3 -m unittest discover -s tools/perf -p 'test_*.py'
python3 tools/perf/bench.py --compiler target/release/dur-next --samples 21 --output dur-perf.json
```

В каждой серии: проверка заимствований на свежей копии `examples/ownership141.dur` и проверка свежей копии `examples/ledger_batch.dur`, повтор без правок, сборка в новый файл и отдельный запуск, который обязан напечатать 910. Для проекта из двух модулей проверяем три редакции: исходную, изменённое тело, затем изменённую сигнатуру вместе с местом вызова. Каждая редакция отдельно собирается и запускается (ожидаем 41, 42, 43), эти контрольные сборки не включаются в время `check`.

JSON содержит сырые отсчёты, медиану, p95 методом ближайшего ранга, версию/идентификатор CLI, размер бинарников, окружение и, при наличии GNU time на Linux, отдельный замер максимального RSS для `check` в КиБ на каждом повторении (вне замера времени). Можно передать путь явно: `--gnu-time /path/to/gnu-time`. При отсутствии GNU time отчёт времени сохраняется, но не подходит для сравнения с бюджетом памяти. Время запуска примера **включает старт процесса**; это не устойчивые операции в секунду и не p95 отдельного запроса сервера. Не измеряем аллокации, 100 тыс. строк, полную холодную сборку toolchain, эффективность кэша компилятора или скорость других бэкендов. Новые рабочие папки не очищают кэш ОС; повторный запуск отдельного CLI не доказывает инкрементальную сборку. Загруженный CI-артефакт на общем хостинге — наблюдение, не доказательство ускорения.

Для контролируемого стенда укажите в обеих сериях **один и тот же** `--runner-id your-fixed-machine` и ≥20 повторений. При неизменных нагрузке, железе, исходнике бенчмарка и окружении можно применить свой бюджет, например:

```sh
python3 tools/perf/compare.py baseline.json candidate.json --max-percent 10 --floor-ms 1
```

Условие: новый p95 ≤ прежний p95 + max(абсолютное послабление, относительное послабление). Код 0 — проходят все сценарии, 1 — нарушен бюджет, 2 — сравнение некорректно. Приведённые 10%/1 мс — пример, не обещание стабильного релиза. Общие GitHub runners намеренно не обозначены как фиксированный стенд. Сравнение не заменяет проверку корректности и ручной разбор измерительного шума.

## Сравнение измеренного поднабора перед релизом

`release_compare214.py` проверяет более строгий контракт, чем обычный
`compare.py`: восемь обязательных p95, размер компилятора, максимальный
размер собранного числового примера и максимальный RSS отдельной проверки.
Отсчёты и статистики должны совпасть при пересчёте. Пропущенный сценарий,
RSS или бюджет означает некорректный отчёт, а не успешное сравнение.

На **своём выделенном Linux-стенде** отдельно соберите утверждённую базу
и нового кандидата из двух чистых рабочих деревьев точных коммитов
(с закреплёнными Rust и зависимостями), в разные каталоги вывода. Например,
для уже проверенных каталогов и идентификаторов:

```sh
cargo build --manifest-path "$BASE_SRC/Cargo.toml" --locked --offline   --release --bin dur-next --target-dir "$BASE_OUT"
cargo build --manifest-path "$CANDIDATE_SRC/Cargo.toml" --locked --offline   --release --bin dur-next --target-dir "$CANDIDATE_OUT"
```

Оба замера делайте из **третьего, одного и того же checkout** с одними
байтами `bench.py` и примеров, в одном окружении (включая версию и SHA-256
GNU time). Укажите точные ранее проверенные коммиты сборок и один и тот же
явный идентификатор стенда. Например, утвердите первый отчёт перед вторым
запуском:

```sh
cd "$BENCH_SUITE"
python3 tools/perf/bench.py --compiler "$BASE_OUT/release/dur-next"   --compiler-commit "$BASE_COMMIT" --runner-id "$RUNNER_ID"   --samples 21 --output baseline.json
# Проверить и утвердить базу и бюджеты до измерения кандидата.
python3 tools/perf/bench.py --compiler "$CANDIDATE_OUT/release/dur-next"   --compiler-commit "$CANDIDATE_COMMIT" --runner-id "$RUNNER_ID"   --samples 21 --output candidate.json
```

`--compiler-commit` записывает заявленный оператором коммит переданного
бинарника, но не доказывает историю его сборки. `suite_git_commit` отдельно
показывает HEAD комплекта замеров; совместимость определяется хешами скрипта
и входов. Без флага для совместимости записывается HEAD комплекта замеров,
такой отчёт не подтверждает происхождение внешнего бинарника. Для ручной
проверки сохраняйте также журналы чистых сборок, их точные SHA и хеши
компиляторов.
Прежде чем измерять кандидата,
проверьте базу, зафиксируйте её точный Git-коммит и SHA-256 файла отчёта,
а затем независимо утвердите бюджет каждого показателя. Посмотрите форму
в [примере политики](release-policy214.example.json): нулевые хеши и
примерные бюджеты в нём нужно заменить утверждёнными значениями.

```sh
python3 tools/perf/release_compare214.py baseline.json candidate.json \
  --policy reviewed-perf-policy.json \
  --candidate-commit <точный-40-символьный-коммит> \
  --candidate-version 'DUR Next 2.1.4-dev' \
  --candidate-binary target/release/dur-next > dur-perf-gate.json
```

В политике `floor` задаётся в единицах показателя: миллисекунды, байты или
КиБ. Граница равна базе плюс максимум из абсолютного и процентного
допусков. JSON сохраняет измерения, границы и хеши входных отчётов.
Код 0 — все измеренные метрики в бюджете, 1 — регрессия в корректных
данных, 2 — сравнение некорректно. При сравнении также проверяются
SHA-256 и размер переданного бинарника кандидата.

Это проверка **поднабора**, а не подтверждение стабильности релиза:
`stable_release_verified` всегда `false`. Метка стенда и совпадающие
метаданные не доказывают физическое оборудование, отсутствие фоновой
нагрузки, происхождение отчёта или чистоту сборки. Запуски на общих GitHub
runners не используйте как измерения с выделенного стенда. Этот протокол
пока не доказывает инкрементальную сборку, пиковую память всего дерева
процессов или производительность представительного сервиса. Для релиза
нужны проверенные исходные измерения, подходящие сценарии и независимое
ревью. Не ослабляйте бюджет после просмотра кандидата только ради кода 0.

## Отдельная нагрузка транзакционного DUR3

```sh
cargo build --locked --offline --release --bin dur
python3 tools/perf/transaction214.py --dur target/release/dur \
  --compiler-commit "$(git rev-parse HEAD)" --samples 21 --output dur3-perf.json
```

Отдельно измеряются повторяемая компиляция DUR → DUR3, успешный переход и
откат перед `return` после 20 000 итераций с записью в staging. Каждый
успешный прогон обязан вернуть 60100 за 220 004 единицы топлива и опубликовать
ровно снимок `[60100, 0, 3]`. В режиме отката на единицу меньше топлива
срабатывает ожидаемая ловушка, а выходного файла нет. В обоих случаях
проверяются неизменность входного снимка, ожидаемые поля отчёта и
повторяемость байткода. Отчёт включает сырые измерения, p50/p95 и хеши
компилятора, сценария, байткода и снимка. Обе ветки проверяют один на один
реальные команды из комплекта, не заглушки.

Время включает запуск CLI, верификацию и ввод-вывод файлов; успешный переход
также синхронизирует новый снимок с файловой системой. Это не скорость одного
опкода или нагрузка сетевой цепочки. Отдельный JSON CI не меняет утверждённые
бюджеты основного компаратора и сам по себе не подтверждает стабильность.

## Замеры проверок после правок в многомодульном проекте (2.1.5)

```sh
cargo build --locked --offline --release --bin dur-next
python3 tools/perf/edit_workload215.py --compiler target/release/dur-next \
  --compiler-commit "$(git rev-parse HEAD)" --modules 24 --samples 21 \
  --output dur-edit-perf.json
```

Отдельный профиль генерирует настоящий scoped-проект из 27 файлов
(настройка по умолчанию): 24 рабочих модуля подключают один общий модуль,
в каждом по 32 вычисляемых функции. В отчёте указаны фактическое число
строк и байтов и хеш каждого файла каждой редакции, так что набор и правки
можно точно сопоставить между прогонами. Размер в 100 тысяч строк не
заявляется. `--modules` принимает 4–32; одинаковую нагрузку сравнивайте
только при одном размере и одинаковых хешах.

Каждое повторение начинается в отдельной папке и замеряет четыре
последовательных запуска `check-json`: первичная проверка, повтор без
правок, после правки только тела функции, затем после правки её публичной
сигнатуры и потребителя. Приложение компилятора копируется во временный
каталог и сверяется по байтам перед и после серии; все команды выполняют
эту же копию. Каждый замер требует успешного результата с пустым stderr
при недоступных из PATH Rust и Cargo. Запись правок, проверка байтов
исходников, отрицательная проверка старого потребителя и нативная сборка
и выполнение каждой из трёх редакций исключены из времени. Нативный
контроль вычисляет все функции и сравнивает результат с отдельной
целочисленной формулой.

Отчёт хранит отсчёты, медиану и p95 ближайшего ранга. Время включает
старт процесса, загрузку проекта, проверку и вывод JSON; кэши ОС не
сбрасываются. Все вызовы являются отдельными процессами: даже быстрый
повтор ничего не доказывает о повторном использовании результатов
компилятором. Это не замер фаз компилятора, аллокаций или пикового RSS и
не релизный порог. `--compiler-commit` записывает заявленный оператором
коммит, а не доказывает происхождение бинарника; для этого нужны записи
отдельной чистой сборки. Файл в Actions — наблюдение, не доказательство
готовности стабильного релиза.

### Сравнение p95 на выделенном стенде

`release_compare215.py` сравнивает четыре p95 профиля
`dur-perf-scoped-edit-observation/2`. Отчёт обычного GitHub runner и
прежний формат `/1` для этого сравнения непригодны. Метка
`--runner-id` является заявлением оператора о выделенном стенде, а не
аттестацией. Используйте один выделенный хост, одинаковые ОС и Rust,
один checkout скриптов, одинаковое число модулей и минимум 20 замеров
на сценарий в обеих сериях. Измерение включает запуск каждого процесса;
компаратор не доказывает инкрементальную сборку, стабильность релиза или
отсутствие соседней нагрузки.

1. Чисто соберите оба точных коммита с закреплёнными инструментами,
   сохраните журналы и оба получившихся бинарника. Из одного checkout
   сценария запустите `edit_workload215.py` для утверждаемой базы с
   `--compiler-commit "$BASE_COMMIT" --runner-id "$FIXED_RUNNER"`
   и сохраните `baseline.json`.
2. Независимо проверьте происхождение компилятора, условия измерения и
   исходный отчёт. Заполните [шаблон](release-edit-policy215.template.json)
   реальными данными и заранее утверждёнными бюджетами. Контекст
   `local` или `github-self-hosted` сопоставляется с отчётами; обычный
   GitHub-hosted и неопознанный CI отвергаются. Зафиксируйте SHA-256
   **байтов файла политики** вне отчёта. Пустой шаблон не принимается.
3. Только после этого измерьте выбранный кандидат аналогично и передайте
   в проверку оба отчёта, бинарники и независимо утверждённый хеш политики:

```sh
python3 tools/perf/release_compare215.py baseline.json candidate.json \
  --policy reviewed-edit-policy.json --approved-policy-sha256 "$REVIEWED_POLICY_SHA" \
  --baseline-binary "$BASE_DUR_NEXT" --candidate-binary "$CANDIDATE_DUR_NEXT" \
  --candidate-commit "$CANDIDATE_COMMIT" --candidate-version "$CANDIDATE_VERSION"
```

Команда заново строит манифест тестового корпуса, сверяет хеши рабочего
скрипта и вспомогательного файла с текущим checkout, сверяет байты обоих
бинарников с отчётами и пересчитывает медиану и p95 из сырых отсчётов.
Допуск для каждого p95: база плюс максимум из абсолютного допуска в
миллисекундах и процентного допуска. Код 0 означает соблюдение всех
четырёх бюджетов, 1 означает регрессию в сопоставимых данных, 2 означает
непригодные входы. `stable_release_verified` всегда `false`. Компаратор
не запускает переданные бинарники и не подтверждает сам историю их сборки
или физический стенд: происхождение, выделенность и утверждение политики
должны подтверждаться вне самого JSON.

### Paired scoped-edit telemetry in development CI

On `dev/dur-2.1.5-readiness`, the performance workflow measures the selected
commit and its exact first parent with the pinned native compiler toolchain
on the same Linux runner. The dedicated job retains each report, the exact
measured development binaries, and the digest manifest in a separate
attempt-scoped artifact. This comparison catches changes relative to the
previous commit and does not replace the independently reviewed fixed-runner
baseline: GitHub-hosted observations cannot approve a threshold or a release.

### Paired local check-session measurement

After building the development compiler, run:

```sh
python3 tools/perf/check_session215.py --compiler target/release/dur-next --modules 24 --samples 20
```

The same scratch fixture and edit revisions go through fresh `check-json`
and a persistent check session, without a Rust toolchain on either measured
PATH. The session can reuse its last checked report for an exact unchanged
project, but still verifies every reachable path and the import policy.
The harness requires identical diagnostics, including a stale signature
rejection, and checks reuse counters before reporting timings.
This local comparison includes fresh-process startup and excludes the
one-time session startup; it is not a release regression threshold.

For a separate large, check-only workload:

```sh
python3 tools/perf/check_session215.py --compiler target/release/dur-next --large --samples 11
```

The large fixture contains 100,000 assignment lines in 51 scoped files, not
padding or comments. It edits one statement in the provider, removes the
consumer's compatibility by changing provider arity, then fixes the client.
Every warm check must agree with the fresh CLI (including the exact stale
consumer error). The fixture requires a single syntax-cache miss at every
edit and no misses on an unchanged request. It does not measure native
code generation or claim general incremental type-checking or a verified
release performance budget. Add `--project-frames` to send those same
changes as unsaved project overlays. The fresh comparison then uses a
new project-overlay process for each frame, while the session reuses
unchanged syntax. The runner also verifies that the saved files did not
change. After timing, it saves each revision in its own temporary directory and
compares every measured overlay diagnostic against a fresh ordinary `check-json`
of those files. These four independent checks contribute no timing samples.
The dev performance workflow retains the two observations separately.

The session observer defaults to the exact `DUR Next 2.1.5-dev` banner.
To repeat it on a separately obtained stable-version binary, pass
`--expected-version 2.1.5 --compiler-commit "$REVIEWED_COMMIT"`.
The two versions are not interchangeable. Each report identifies the four
source revisions by SHA-256 over a sorted file-name/file-digest manifest.
These hashes support repeatable comparisons; they do not prove compiler
build provenance, operator approval, physical runner isolation or a release.
No stable-version binary is produced by this benchmark.

### Direct scalar native backends

```sh
python3 tools/perf/direct_backends215.py --compiler target/release/dur-next --samples 20 --cases 192 --direct
```

Omit `--direct` away from GNU/Linux x86-64. The benchmark builds and runs
the exact same arithmetic oracle program, interleaves backends, discards one
warmup pass, and compares outputs before reporting each sample. It measures
elapsed build time, process-inclusive execution time and bytes of the output
file. This is a fixed local workload with different host compiler drivers and
optimization strategies; it is not an approved release regression budget or
a prediction about entire projects.

### Batch check observation

`python3 tools/perf/check_batch215.py --before /path/to/old/dur-next --after /path/to/new/dur-next`
compares compiler binaries using the same 32-entry shared-module workload.
It alternates order and rejects differences in the complete diagnostic
response. The report is a local observation, not an accepted stable
performance threshold or a full incremental compilation benchmark.
