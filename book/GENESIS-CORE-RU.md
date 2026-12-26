# DUR 3.0 Genesis с нуля: практический справочник Core

**Экспериментальная глава.** Примеры Core ниже проверены реальным
компилятором Phase77 (профиль DURIR 8 i64-bool-checked), глава о
самокомпиляции CIBA проверена нативным DUR-инструментом Phase78.
Это не обещание готовности Stable и не полная спецификация задуманного
языка. Не все примеры из исторической книги относятся к этому профилю.

Исходники всех упражнений: [examples/genesis/tutorial](../examples/genesis/tutorial/).
[Предыдущая глава IR8](GENESIS-RU.md) содержит введение в Morph,
Trinity и Sentinel. Смотрите фактические границы в [PROGRESS](../PROGRESS.md).

## 1. Как запустить и убедиться, что работает именно Genesis

Открыть терминал в корне репозитория (источники, а не только архив Studio):

```sh
cargo build --locked --bin dur-genesis --bin dur-next
./target/debug/dur-genesis --version
./target/debug/dur-genesis typed capabilities
```

Команды ниже указаны для macOS/Linux; на Windows подставьте
`target\debug\dur-genesis.exe` и `dur-next.exe`. В этой главе реальные
исполнения и экспорт проверены в Linux x86-64, поэтому это не заявка на
отдельную нативную квалификацию Windows или Apple M5.

Команда `typed check` проверяет допустимость исходника в поддерживаемом
подмножестве; `typed run` запускает чистую скалярную VM. Она не предоставляет
доступ к сети или файлам и не удостоверяет корректность всего машинного
кода. Наследуемый компилятор `dur-next` используется отдельно для нативных
экспериментов самокомпиляции. Не заменяйте им Genesis и наоборот.

## 2. Первые функции, типы и изменяемые переменные

[01_scalars.dur](../examples/genesis/tutorial/01_scalars.dur):

```dur
pure int add(int a, int b) { return a + b; }
pure bool positive(int x) { return x > 0; }
int main() {
    mut int answer = add(20, 20);
    answer = answer + 2;
    if (positive(answer) && answer == 42) { return answer; }
    else { return 0; }
}
```

```sh
./target/debug/dur-genesis typed check examples/genesis/tutorial/01_scalars.dur
./target/debug/dur-genesis typed run examples/genesis/tutorial/01_scalars.dur
./target/debug/dur-genesis typed run examples/genesis/tutorial/01_scalars.dur --function add --arg 20 --arg 22
```

В обеих командах запуска JSON содержит `"outcome":"returned"` и
`"value":{"int":"42"}`. Число передаётся строкой, чтобы не потерять точность
в JSON. Поля fuel/trace зависят от выполненной функции и режима.

| Запись | Значение в IR8 |
|---|---|
| `int x = 20;` | неизменяемое знаковое целое i64 |
| `mut int x = 20;` | изменяемое локальное значение, инициализация обязательна |
| `bool b = true;` | Bool, без неявного преобразования из int |
| `x = x + 2;` | вычислить правую часть, затем обновить x |
| `pure int f(int a)` | функция с явно объявленной чистотой |
| `if (b) { return 1; } else { return 0; }` | выполняется только выбранная ветвь |

У `int` диапазон от −9223372036854775808 до 9223372036854775807.
Операции +, −, *, /, %, сдвиги и битовые операции проверяются в их
поддерживаемых формах; сравнения возвращают Bool. Деление знаковое с
усечением к нулю, остаток связан с такой частной. Переполнение или деление на
ноль выдаёт trap, а не молча меняет число. `&&` и `||` допускают ленивый
выбор в поддержанном условии. Обычные аргументы вычисляются по порядку.

Попробуйте поставить максимальное число и добавить единицу:

```sh
./target/debug/dur-genesis typed run examples/genesis/tutorial/01_scalars.dur --function add --arg 9223372036854775807 --arg 1
```

Ожидается `"outcome":"trapped"` и `"kind":"overflow"`.
Это контролируемый отказ программы, не крах компилятора.

## 3. Generics и статические traits

[02_generics.dur](../examples/genesis/tutorial/02_generics.dur):

```dur
trait Numeric {}
trait Flag {}
impl Numeric for int {}
impl Flag for bool {}
T choose<T:Numeric,U:Flag>(T x,U flag) {
    U saved = flag;
    return x;
}
int main() { return choose::<int,bool>(42,true); }
```

T и U — два явных параметра типа. Вызов указывает конкретные типы
`::<int,bool>`. Пустые traits выступают проверяемыми ограничениями:
реализация `Numeric for int` должна существовать. Создаются конкретные
скалярные варианты функций; пустой trait не является объектом во время
выполнения.

[03_static_traits.dur](../examples/genesis/tutorial/03_static_traits.dur)
демонстрирует два настоящих статических метода с реализациями для int и bool.
Например вызов `Choice::int::score(20,Choice::bool::score(true,21))`
возвращает 42. Тип получателя метода указывается явно. В этой узкой версии
нет объектов trait, виртуальных таблиц, унаследованных методов, defaults,
associated types, произвольных ограничений и обобщённых агрегатов.

```sh
./target/debug/dur-genesis typed run examples/genesis/tutorial/02_generics.dur
./target/debug/dur-genesis typed run examples/genesis/tutorial/03_static_traits.dur
```

## 4. Владение и локальные заимствования

[04_scoped_loans.dur](../examples/genesis/tutorial/04_scoped_loans.dur):

```dur
int main() {
    mut int value = 20;
    {
        mut ref int parent = mut ref value;
        {
            ref int child = ref parent;
            int saved = *child;
            *parent = saved + 22;
        }
    }
    return value;
}
```

- `mut ref int parent = mut ref value;` — эксклюзивное локальное
  заимствование скалярного владельца.
- `ref int child = ref parent;` — явное дочернее разделяемое заимствование.
- `*child` читает значение, `*parent = ...` записывает его только при
  отсутствии конфликта с живым дочерним заимствованием.
- Последнее использование child — чтение в saved. После него запись через
  parent разрешается. Завершение блока не создаёт физический указатель
  в IR8: проверенные ссылки сводятся к исходному скалярному владельцу.

Запустите правильный пример, затем специально ошибочный:

```sh
./target/debug/dur-genesis typed run examples/genesis/tutorial/04_scoped_loans.dur
./target/debug/dur-genesis typed check examples/genesis/tutorial/11_conflict_negative.dur
```

Первый возвращает 42. Второй **должен** завершиться с DUR-O002 и двумя
исходными диапазонами байтов: `conflicting access` и `live loan`.
В отрицательном примере запись через parent находится перед последним
чтением child. Это реальная проверка оригинального графа потока управления
до преобразования ссылок.

Поддерживаются прямые локальные Bool/i64 ссылки, цепочки разделяемых
повторных заимствований (до четырёх рёбер), до 16 заимствований в функции
и 32 в модуле; вложенные линейные блоки — до четырёх уровней. В функции
с заимствованием нельзя затенять живые имена владельцев/ссылок. Допускается
также заимствование в каждой ветви конечного корневого if, как в
[05_branch_loans.dur](../examples/genesis/tutorial/05_branch_loans.dur).

```sh
./target/debug/dur-genesis typed run examples/genesis/tutorial/05_branch_loans.dur
./target/debug/dur-genesis typed run examples/genesis/tutorial/05_branch_loans.dur --function choose --arg 20 --arg false
```

Первый возвращает 42; второй выбирает ветвь с делением на ноль и
выдаёт `division_by_zero`. В обеих ветвях компилятор проверяет
заимствования заранее, но вычисляет лишь выбранную ветвь.
Это не общий borrow checker всего IR8: возврат ссылки наружу,
передача ссылок через ABI, память кучи, эксклюзивное повторное
заимствование, неявное копирование ссылок и RAII остаются за пределами
данного проверенного подмножества.
[Точные границы](../docs/GENESIS-TERMINAL-BRANCH-LOANS.md).

## 5. Массивы, Option, Result и pattern matching

[06_array_lookup.dur](../examples/genesis/tutorial/06_array_lookup.dur):

```dur
int lookup(int index) {
    int[3] values = [10,20,42];
    match (array_get(values,index)) {
        Option::Some(value) => { return value; },
        Option::None => { return -1; }
    }
}
int main() { return lookup(2); }
```

`array_get` в этом профиле используется в конечном match с явными двумя
ветвями. Индекс вычисляется один раз; отрицательный или слишком большой
индекс выбирает None, а не читает чужую память. Массив неизменяемый,
из 1–8 Bool/i64 элементов при таком динамическом выборе. Прямой
динамический `values[index]` и изменение массива не поддерживаются
в данном typed-профиле.

```sh
./target/debug/dur-genesis typed run examples/genesis/tutorial/06_array_lookup.dur --function lookup --arg -1
./target/debug/dur-genesis typed run examples/genesis/tutorial/06_array_lookup.dur --function lookup --arg 3
```

Оба возвращают −1. В [07_option.dur](../examples/genesis/tutorial/07_option.dur)
локальный `Option<int>` выбирается через один if. В
[14_result.dur](../examples/genesis/tutorial/14_result.dur) известный
`Result<int,bool>::Ok(42)` извлекается исчерпывающим match. Поддержано
конкретное локальное скалярное подмножество, не ABI Option/Result, оператор
`?` или произвольные комбинаторы.

[10_scalar_match.dur](../examples/genesis/tutorial/10_scalar_match.dur)
показывает match по знаковым целым: 1–8 неповторяющихся литеральных ветвей
и обязательный последний `_`, каждая с одним return. Сравниваемое
выражение вычисляется один раз. Вложенные/произвольные guards и
деструктуризация в этом integer-профиле не поддерживаются.

## 6. Comptime и конечные циклы IR8

[08_comptime.dur](../examples/genesis/tutorial/08_comptime.dur) вычисляет
`comptime int answer = add(20,22);` с явно pure функцией и
`comptime bool ready = positive(answer);` **до выполнения программы**.
Предел — до восьми таких вычислений на модуль, 8192 VM-инструкции
на вычисление. Нельзя использовать параметры времени выполнения,
произвольный внешний ввод-вывод, общую рефлексию или макросы.

[09_guarded_range.dur](../examples/genesis/tutorial/09_guarded_range.dur):

```dur
int total(int n) {
    if (n >= 0 && n <= 7) {
        mut int result = 21;
        for (int i in 0..n) { result += i; }
        return result;
    } else { return -1; }
}
int main() { return total(7); }
```

Сумма от 0 до 6 плюс 21 даёт 42. Для n=8 программа возвращает
явно указанный fallback −1. Это конечное разворачивание вариантов,
допускающее один корневой guarded range с верхним пределом 1..7,
не общий произвольный цикл while. Литеральные диапазоны отдельно
допускают разворачивание до 32 итераций.

## 7. Сохранение IR, Morph и воспроизводимый запуск

Создайте новую пустую папку для результатов (команды с --out
не перезаписывают существующие файлы):

```sh
mkdir -p tutorial-output
./target/debug/dur-genesis typed ir examples/genesis/tutorial/04_scoped_loans.dur --out tutorial-output/loans.durir
./target/debug/dur-genesis typed recover tutorial-output/loans.durir --out tutorial-output/recovered.dur
./target/debug/dur-genesis typed run tutorial-output/recovered.dur
./target/debug/dur-genesis typed convert tutorial-output/loans.durir --to c --out tutorial-output/loans.c
./target/debug/dur-genesis typed convert tutorial-output/loans.durir --to rust --out tutorial-output/loans.rs
cc -std=c11 -O2 tutorial-output/loans.c -o tutorial-output/loans-c
rustc --edition=2021 -O tutorial-output/loans.rs -o tutorial-output/loans-rust
./tutorial-output/loans-c
./tutorial-output/loans-rust
```

Обе нативные программы печатают 42. Восстановленный исходник может
содержать скалярные присваивания и внутренние функции, а не первоначальные
объявления ссылок, traits или match. Смысл поддержанного подмножества
проверяется, но исходное написание и перенос любой программы не обещаются.

## 8. Самокомпиляция: настоящие компиляторные модули на DUR

Это отдельный эксперимент, а не команда typed IR8 и не полный bootstrap.
Исходники компилятора на DUR используют scanner, parser, типизированный
кодировщик и независимый проверяющий декодер. Они собираются старым
рабочим Rust bootstrap `dur-next build` в нативные программы. Эти программы
обрабатывают другой исходник, создают версионированный байткод и исполняют
его в DUR-написанной VM.

[12_cib9_source.dur](../examples/genesis/tutorial/12_cib9_source.dur)
использует изменяемый int, деление и присваивание; CIB9/CIA9.
[13_ciba_source.dur](../examples/genesis/tutorial/13_ciba_source.dur)
компилирует один настоящий while с двумя изменяемыми значениями;
CIB10 имеет четырёхбайтовые magic CIBA/CIAA. В VM есть общий лимит 512
инструкций на запуск (включая прыжки и return). Если не успела завершиться,
она возвращает `TRAP fuel PC`, где PC — следующая неисполненная инструкция.
Это настоящая ограниченная VM, не общий IR8 while.

Сборка четырёх независимых нативных адаптеров:

```sh
mkdir -p tutorial-output
./target/debug/dur-next build examples/genesis/selfhost/typed_mutable_emit.dur tutorial-output/cib9-emit
./target/debug/dur-next build examples/genesis/selfhost/typed_mutable_run_wire.dur tutorial-output/cib9-run
./target/debug/dur-next build examples/genesis/selfhost/typed_while_emit.dur tutorial-output/ciba-emit
./target/debug/dur-next build examples/genesis/selfhost/typed_while_run_wire.dur tutorial-output/ciba-run
```

Проверяющий скрипт создаёт временную директорию с явным
DUR_STORAGE_ROOT, формирует типизированные числа во входном wire,
сохраняет полученный hex-байткод и вызывает VM. Никакого произвольного
доступа к файлам компьютера:

```sh
python3 tools/genesis/qa/tutorial_ru_gate.py target/debug/dur-genesis \
  --native \
  --cib9-emit tutorial-output/cib9-emit --cib9-run tutorial-output/cib9-run \
  --ciba-emit tutorial-output/ciba-emit --ciba-run tutorial-output/ciba-run
```

Для входа (82,2) CIB9 выдаёт RESULT I64 42. Для n=10 CIBA выдаёт
RESULT I64 45 (сумма 0..9). Параметры, слоты мутабельности и типы проверяет
независимый декодер до выполнения. В обоих форматах некорректный вход
отвергается, а оригинальные файлы остаются неизменными.
Точные форматы: [CIB9](../docs/GENESIS-SELFHOST-CIB9-MUTATION.md),
[CIBA](../docs/GENESIS-SELFHOST-CIBA-WHILE.md).
Полная самокомпиляция Rust bootstrap на DUR пока не реализована.

## 9. Таблица границ и упражнения

| Что попробовать | Что действительно подтверждено здесь | Чего не обещаем |
|---|---|---|
| scalar, helpers, checked arithmetic | int/bool, локальная мутация, ленивые конечные условия | произвольные типы, эффекты, общий runtime |
| Generics/traits | два явных scalar параметра, пустые маркеры, статические методы | динамические объекты, полная система traits |
| заимствования | проверенные локальные scalar loans, явные shared reborrow, конечные ветви | heap, RAII, reference ABI, полноценное владение |
| array, Option, Result | ограниченные локальные match, безопасный array_get | sum ABI, ?, общая коллекция с мутацией |
| comptime, range | ограниченное вычисление pure, конечное разворачивание | макросы, общие динамические циклы IR8 |
| CIB9/CIBA | отдельный нативный parser/bytecode/VM на DUR | общий компилятор, исполнение произвольной программы |

Упражнения:
1. Измените add(20,20) на add(19,21), оставьте проверку на 42:
   результат должен остаться 42.
2. Уберите impl Numeric for int: проверка generic вызова должна отказать.
3. Переместите запись в отрицательном примере после чтения child и верните
   сохранённое значение: изучите, почему первоначальный конфликт исчезает.
4. Измените индекс массива на 3: результат −1.
5. Запустите только Core-гейт: `python3 tools/genesis/qa/tutorial_ru_gate.py target/debug/dur-genesis`.
   Он проверяет все 11 положительных примеров, canonical IR и recovery,
   дополнительные границы, исправленный конфликт и два обязательных отказа. Нативные флаги
   добавляют отдельные исполнения; отсутствие флагов не считается
   пройденным нативным тестированием.

Не путайте успешно пройденную конечную проверку с доказательством
корректности любой программы. Sentinel, Trinity и Shield описывают
конкретные проверяемые модели и предположения; их состояния и ограничения
нужно читать отдельно. Изучайте фактические возможности, а не только
проектную дорожную карту.
