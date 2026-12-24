# DPM: локальный проект Genesis (эксперимент)

Рабочий минимальный проектный CLI без зависимостей. Старые команды `dur build FILE.dur FILE.durb` и `dur run FILE.durb` не изменены.

```sh
dur-genesis new alpha
dur-genesis project lock alpha
dur-genesis project check alpha
dur-genesis project build alpha
dur-genesis project run alpha
```

Ожидаемое значение результата VM — `42`. Команда `build` создаёт канонический `alpha/project.durir`, не нативный исполняемый файл. Можно использовать те же новые команды через обычный `dur`.

`dur.project` состоит из заголовка `DURPROJECT 1`, имени, версии и единственного `.dur` entry. `dur.lock` — SHA-256 содержимого manifest, source и канонического IR. При изменении любого из них проверка/сборка/запуск отказываются выполнять проект. Старый lock и результат сборки автоматически не перезаписываются: проверьте свои изменения и осознанно переместите старый lock/артефакт перед новой сборкой.

Никаких сетевых запросов, исполнения зависимостей, автоматических загрузок, установки, подписей издателей или системной изоляции. Для **отдельной** проверки локального графа зависимостей есть [offline resolver](GENESIS-DPM-OFFLINE-DEPS-RU.md) с собственным форматом envelope; это ещё не подключение пакетов к компилятору. [Контракт](adr/0243-genesis-local-project-and-dependencies.md).
