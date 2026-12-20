# DUR3: обработка прогресса порциями

Это пример профиля разработки DUR 2.1.5, не стабильный релиз.
`progress.dur` обновляет два постоянных счётчика: выполнено и осталось.
Размер порции передаётся отдельно как аргумент только для чтения.
`loop`, `else if`, `+=` и `-=` работают с существующим форматом DUR3.

Запустите из этого каталога с собранным `dur` в PATH:

```sh
dur build-transaction progress.dur progress.durb
dur make-dur3-state input.d3s 10 32
dur make-dur3-state args.d3s 9
dur run-dur3-args-v1 progress.durb input.d3s args.d3s after.d3s --fuel 240
dur inspect-dur3-state after.d3s
```

Вызов вернёт `42`, использует 240 единиц топлива и запишет
состояние `[42, 0]` в новый файл. Проверьте откат отдельным вызовом:

```sh
dur run-dur3-args-v1 progress.durb input.d3s args.d3s short.d3s --fuel 239
dur inspect-dur3-state input.d3s
```

При бюджете 239 единиц результатом будет `rolled_back`, файл
`short.d3s` не появится, а вход останется `[10, 32]`. Выходные файлы
должны иметь новые имена: рантайм не перезаписывает существующие файлы.
Значения топлива относятся к этому точному байткоду.
