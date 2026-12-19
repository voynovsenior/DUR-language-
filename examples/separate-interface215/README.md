# Раздельная проверка модуля и потребителя

Из корня архива или репозитория (Windows: используйте `cmd.exe` и `dur-next.exe` вместо `./dur-next`):

```sh
./dur-next emit-interface examples/separate-interface215/provider/math.dur > supplied.duri
./dur-next verify-interface examples/separate-interface215/provider/math.dur examples/separate-interface215/expected.duri
./dur-next check-with-interfaces examples/separate-interface215/consumer/main.dur examples/separate-interface215/expected.duri supplied.duri
```

Первая команда проверяет тело поставщика и печатает канонический интерфейс.
Вторая сверяет текущий исходник с ожидаемым контрактом. Третья сверяет
два интерфейса и проверяет потребителя без исходников поставщика и Rust.
Результат третьей команды: `OK (interface check only)`. Файл `.duri` не
является исполняемым объектом и не заменяет исходник при обычной сборке.
