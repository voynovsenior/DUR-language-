# Повторное выполнение переходов состояния

    dur-next package check-deterministic examples/deterministic-ledger214
    dur-next package run-deterministic --profile debug examples/deterministic-ledger214
    dur-next package run-deterministic --profile speed examples/deterministic-ledger214

Два запуска должны дать одно число: `4258`, то есть балансы `42` и `58`.
Сумма сохраняется. Недопустимый перевод оставляет старое состояние;
некорректное входное состояние выдаёт `-1`. Ключей, сети, времени,
файлов и случайности в программе нет. Скалярное число в примере
не является форматом состояния DURchain, а функция не обеспечивает
согласование узлов или атомарную запись в хранилище.
