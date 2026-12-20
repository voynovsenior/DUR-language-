# DUR Next 2.1.5-dev: запуск из ZIP

Это предварительная сборка для одной указанной ОС и архитектуры. Распакуйте **весь** архив; запустите терминал в папке с `dur-next` (Windows: `dur-next.exe`).

**macOS или Linux:**

```sh
./dur-next --version
./dur-next check examples/ownership141.dur
./dur-next check-json examples/ownership141.dur
./dur-next run examples/ownership141.dur
```

**Windows, PowerShell:**

```powershell
.\dur-next.exe --version
.\dur-next.exe check examples\ownership141.dur
.\dur-next.exe check-json examples\ownership141.dur
.\dur-next.exe run examples\ownership141.dur
```

`--version` выдаёт `DUR Next 2.1.5-dev`. Проверка данного примера не требует Rust или Cargo; ожидаемый ответ `check` — `OK`. Для `run` и `build` нужна локальная цепочка Rust и компоновщик; для хостовой библиотеки также Cargo и доступ к зависимостям либо предварительно заполненный кэш. В этом примере `run` выводит `142`. Защиту операционной системы для запуска отключать не требуется; неподтверждённым бинарникам не доверяйте.

**Проверка рабочего пространства (Python 3):**

```sh
python3 tools/workspace/dur_workspace.py verify examples/workspace214
python3 tools/workspace/dur_workspace.py check examples/workspace214 --compiler ./dur-next
python3 tools/workspace/dur_workspace.py run examples/workspace214 --compiler ./dur-next
```

В PowerShell используйте `python` и `--compiler .\dur-next.exe`. Ожидаемые ответы по порядку: `verified`, `OK`, `214`. Менеджер проверяет версии и содержимое локальных зависимостей и поддерживает закреплённые внешние исходники в автономном кэше. Запросов к сетевому реестру нет. Документ об ограничениях языка и статусе готовности: [DUR 2.1.5-dev](docs/DUR-2.1.5-READINESS-RU.md). Поставка CLI не включает IDE, Rust, внешние SDK и не означает поддержку системного ядра или Android.

Рядом с архивом находится файл `.zip.sha256`. Перед распаковкой можно сверить контрольную сумму ZIP через `shasum -a 256` (macOS), `sha256sum` (Linux) или `Get-FileHash -Algorithm SHA256` (PowerShell). Контрольная сумма позволяет проверить полученные байты, но не заменяет цифровую подпись издателя.

Версия всего комплекта проверяется одинаково через dur-next --suite-version
или dur --suite-version. Старый dur --version сохраняет прежний номер
интерфейса команды dur; это не номер версии комплекта.

Пример `examples/nested-record-loans214.dur` проверяется командой `check`
без Rust. С установленным Rust команда `run` печатает `42`. Ссылки на
скалярные поля в разных ветвях вложенной записи не конфликтуют; одновременный
доступ к заимствованному полю через саму запись проверяется компилятором.

Пакетный пример `examples/warehouse215` проверяется через `package check` без Rust.
С установленным Rust выполните `package run --profile speed examples/warehouse215`: ожидаемый остаток — `35`.

**Пример из двух файлов: расчёт среднего балла.** В папке распакованного архива:

```sh
./dur-next package check examples/gradebook215
./dur-next package build examples/gradebook215 gradebook
./gradebook A B B I
```

Ответ `333` означает 3,33: незавершённый курс `I` не входит в среднее. Для сборки нужен Rust и зависимости, как указано выше. На Windows используйте `.\dur-next.exe`, при сборке назовите результат `gradebook.exe` и запустите `.\gradebook.exe A B B I`. [Описание примера](examples/gradebook215/README.md).

В поставку с `dur` входит [описание формата D3B1](docs/adr/0082-d3b1-atomic-transaction-batches.md).
Из папки архива можно проверить атомарное применение двух контрактов без
Rust и Cargo; команды создают новые файлы и не перезаписывают существующие:

```sh
./dur build-transaction examples/dur3_source214/contract.dur add.durb
./dur make-dur3-state start.d3s 40 2
./dur make-dur3-batch twice.d3b 6 add.durb 6 add.durb
./dur run-dur3-batch twice.d3b start.d3s finish.d3s
./dur inspect-dur3-state finish.d3s
```

Ожидаемые итоговые слоты: `["44","2"]`. Исходные слоты остаются
`["40","2"]`; при ловушке новой записи состояния не будет.

[Пример раздельной проверки интерфейса](examples/separate-interface215/README.md)
показывает, как сверить контракт модуля и проверить потребителя без доступа
к исходникам поставщика. Это проверка типов, не нативная линковка.

В примере `examples/borrowed-receivers215.dur` метод трейта принимает
явное исключительное заимствование, а читающий метод — общее. Команда
`./dur-next check examples/borrowed-receivers215.dur` работает без Rust.
С установленным Rust команда `run` для того же файла печатает `42`.

В примере `examples/projected-record-loans215.dur` функция возвращает
ссылку на конкретное вложенное поле входной записи. Пока ссылка
используется, вся переданная запись защищена от изменений. После её
последнего чтения пример меняет соседнее поле и выводит `42`.
Подробнее: [контракты заимствований](docs/adr/0102-shared-record-projection-lifetimes.md).

Команда `dur run-dur3-args-v1` передаёт сохраняемое состояние и аргументы
двумя отдельными файлами. Программа не может записывать в аргументы, а
при успехе публикуется только состояние. Аргументы доступны программе
для чтения и не являются секретными. См. [описание ABI](docs/adr/0111-dur3-readonly-argument-abi.md).

`./dur-next plan-native-json examples/ownership141.dur` показывает,
какие функции прошли проверку промежуточного кода, а какие используют
резервный путь после обычной проверки исходника. Для пакета используйте
`./dur-next package plan-native-json examples/warehouse215`.
Эти команды не запускают Rust или Cargo и не выполняют программу.

В `examples/typed_text215.dur` функции `try_text_char_at` и
`try_text_scalar_slice` работают с символами Unicode, без преобразования
в байтовые индексы. `./dur-next check examples/typed_text215.dur` не требует
Rust; `run` с установленным Rust выводит `42`.
[Правила](docs/adr/0216-typed-scalar-text-access.md) относятся к обычному
профилю, не к детерминированной VM.

Если редактор использует `tools/lsp/dur_lsp.py` из этого ZIP, проверка
учитывает несохранённые изменения и в главном файле, и в достижимых
импортах, не записывая их на диск. С прежним компилятором мост сохраняет
режим проверки только главного буфера.
[Формат проверок и границы](docs/adr/0220-bounded-reachable-source-overlays.md).

Для редактора с поддержкой LSP укажите локальный сервер (нужен Python 3.10+):

```sh
python3 tools/lsp/dur_lsp.py --compiler ./dur-next --entry /путь/к/проекту/main.dur
```

В Windows используйте `python` и `.\dur-next.exe`. Запускайте из распакованной папки; сервер общается с редактором через стандартные ввод и вывод.
