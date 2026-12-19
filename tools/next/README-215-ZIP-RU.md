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
