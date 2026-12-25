# DUR Genesis с нуля: практическая глава IR8

Состояние: разработка Phase61, **не стабильный язык целиком**.
Эта глава перечисляет именно проверенные команды и конструкции в typed
профиле, в отличие от проектного синтаксиса [общей книги DUR](README.md).
Для скачивания проверенного раннего preview Mac ARM64/Windows x64 см.
[GitHub Releases](https://github.com/voynovsenior/DUR-language-/releases/tag/genesis-v3.0.0-dev-phase50).
C# и Kotlin, два параметра, JS-импорт и marker constraints требуют более
новой сборки из соответствующей ветки.

## 1. Собери компилятор или используй готовую версию

Из корня исходного проекта:

```sh
cargo build --locked --bin dur-genesis
./target/debug/dur-genesis --version
./target/debug/dur-genesis typed capabilities
```

Далее обозначим путь как `dur-genesis`. Если бинарник не в PATH,
подставь полный путь. Старый `dur-next`, `dur` и новый typed-профиль
не являются взаимозаменяемыми. Не заменяй существующий установленный
компилятор или файлы проекта до проверки в отдельной папке.

## 2. Первая программа

Создай новый файл `demo.dur`:

```c
int add(int a, int b) { return a + b; }
int main() { return add(20, 22); }
```

```sh
dur-genesis typed check demo.dur
dur-genesis typed run demo.dur
dur-genesis typed run demo.dur --function add --arg 20 --arg 22
```

`check` проверяет допустимость подмножества и типы, не сертифицирует
машинный код. Успешный запуск возвращает JSON с полями
`"outcome":"returned"`, `"value":{"int":"42"}`. Значение int
представлено строкой, чтобы не терять точность 64-битного числа.

### Числа и логика

В IR8 `int` — знаковое проверяемое 64-битное целое; `bool` — true/false.
Нет молчаливого преобразования одного типа в другой. Для целых действуют
проверяемые +, -, *, /, %, сдвиги и битовые &, |, ^, ~; сравнения дают bool.
Деление округляется к нулю, переполнение, деление на ноль и неправильный
сдвиг дают явный trap. В `&&`, `||` не выполняется ненужная ветвь,
но обычные аргументы функций вычисляются по порядку, даже если
соответствующее значение потом не используется.

## 3. Изменяемые локальные переменные и выбор

В поддерживаемых функциях возможны ограниченные последовательные обновления
скалярных локальных, литеральные циклы фиксированной длины и выбранные
условные переходы. Попробуй:

```c
int main() {
    mut int x = 20;
    x = x + 22;
    return x;
}
```

Примеры сложнее находятся в `examples/genesis`. Не считай, что работает
произвольная динамическая рекурсия, бесконечный цикл или доступ к ОС
в этом профиле.

## 4. Generics и маркерные ограничения

Проверенный пример из Studio Phase61:

```c
trait Numeric {}
trait Flag {}
impl Numeric for int {}
impl Flag for bool {}
T first<T:Numeric,U:Flag>(T x,U y) {
    U y2 = y;
    return x;
}
int main() { return first::<int,bool>(42,true); }
```

Два независимых явных скалярных параметра проверяются перед
специализацией. В принятом примере trait — пустой прямой маркер,
не динамический интерфейс. Удали `impl Numeric for int {}` — проверка
должна завершиться отказом. Профиль ещё не поддерживает произвольные
методы, associated types, динамическую диспетчеризацию или владение через
эти маркеры.

## 5. DUR IR, Morph и обратное восстановление

Из сохранённого проверяемого исходника:

```sh
dur-genesis typed ir demo.dur --out demo.durir
dur-genesis typed recover demo.durir --out recovered.dur
dur-genesis typed run recovered.dur
dur-genesis typed convert demo.dur --to csharp --out DurProgram.cs
dur-genesis typed convert demo.dur --to rust --out demo.rs
```

Для typed IR8 подтверждены текстовые экспорты C, Rust, Python, Go,
JavaScript, C++17, TypeScript, Java, WebAssembly WAT, Zig, Kotlin и C#.
Это экспорт поддержанного пересечения, не перенос любого проекта.
Команда не перезаписывает существующий выходной файл.

Ограниченный исходный импорт C/Rust/Python/Go и аннотированного JS
не равен обратному восстановлению произвольного машинного бинарника.
В Phase61:

```sh
dur-genesis typed import-source examples/genesis/import_javascript_demo.mjs --from javascript --out imported.dur
dur-genesis typed run imported.dur
```

Импорт распознаёт явные JSDoc bigint/boolean, чистые функции и
проверяемые операции; не исполняет импортируемый JS. Number, неявное
приведение типов, сгенерированный ESM-обёртка и неподдержанные конструкции
отклоняются. Обычный JS-проект или его библиотеки не переносится автоматически.

## 6. Ресурсы, Sentinel и Trinity

```sh
dur-genesis typed shield demo.dur --budget 64 --slot-budget 64
dur-genesis typed run demo.dur --trace 20
```

На приведённом выше примере с маркерами проверено: max_fuel=8,
max_call_depth=2, max_live_scalar_slots=4. Это логические ресурсы чистой
VM, не лимиты RAM/потоков операционной системы.

Trinity сравнивает конечные наборы входов VM/Node с явно выбранным
исполняемым Node и независимым SHA-256. Sentinel умеет проверять дополнительные
узкие машинные/условные профили; VERIFIED относится только к заявленной
математической модели и предположениям. Не путай успешные тесты, доказательство
при заданных предусловиях и универсальную сертификацию. Подробнее:
[Trinity](../tools/genesis/TRINITY.md), [условные доказательства L3/L4](../tools/genesis/sentinel/proof-l3-l4-explicit-preconditions.md).

## 7. Что дальше и миграция

Оставь старый DUR 2.1.5 в отдельной папке. Проверь каждую переносимую функцию
через typed check, VM и сравнение результатов с предыдущей программой.
Для неподдержанного кода не подменяй смысл упрощением: сохрани оригинал и
адаптируй явно. Отдельные SDK-кодеки, кольцевая очередь и CPU-тензоры
работают через наследуемый dur-next и не являются частью чистого typed IR8.
Смотри [фактический PROGRESS](../PROGRESS.md) и [границы реализации](../docs/GENESIS-PHASE61-EVIDENCE.md).
