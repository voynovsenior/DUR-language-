# Заимствования int и bool

`lib.value.editor` возвращает эксклюзивную ссылку на входной `int`.
`*edit` читает значение, а `*edit = ...` изменяет его. После последнего
использования `edit` исходное число снова можно прочитать напрямую.
`lib.value.observe` возвращает разделяемую ссылку на `bool`.

    dur-next package check examples/scalar-borrows214
    dur-next package run examples/scalar-borrows214

Ожидается `OK` и `42`. Ссылки на поля, срезы и произвольные типы
эта демонстрация не поддерживает.
