# DUR 3.0 Genesis — быстрый старт

**Предварительная экспериментальная CLI-сборка 3.0.0-dev, IR1–IR7 (новые возможности требуют соответствующей сборки).**
Это новое ограниченное ядро Genesis, а не стабильный релиз DUR 3.0. Оно не
устанавливает DUR Studio, не заменяет установленные DUR 2.x и не подтверждает
совместимость со всеми прежними программами.

## 1. Запуск на MacBook M5

Архив для Apple Silicon (M1–M5):
`DUR-Genesis-3.0.0-dev-macOS-arm64.zip`.
Для Linux на x86-64: `DUR-Genesis-3.0.0-dev-Linux-x64.zip`.
Скачайте архив для своей архитектуры и соответствующий файл `.zip.sha256`
из одного релиза. В Терминале перейдите в папку загрузок:

```sh
cd ~/Downloads
shasum -a 256 -c DUR-Genesis-3.0.0-dev-macOS-arm64.zip.sha256
```

В Linux вместо этого можно выполнить:

```sh
sha256sum -c DUR-Genesis-3.0.0-dev-Linux-x64.zip.sha256
```

Результат должен содержать `OK`. При несовпадении не запускайте файл.
SHA-256 проверяет соответствие опубликованной контрольной сумме, но не
заменяет доверенную подпись разработчика.

Распакуйте архив в **новую пустую папку**, не поверх установленного проекта.
Например, для macOS:

```sh
mkdir ~/Downloads/dur-genesis-preview && \
  unzip -n DUR-Genesis-3.0.0-dev-macOS-arm64.zip -d ~/Downloads/dur-genesis-preview && \
  cd ~/Downloads/dur-genesis-preview
file bin/dur-genesis
./bin/dur-genesis --version
./bin/dur-genesis capabilities
```

Если папка уже существует, выберите новое имя и не продолжайте поверх
старого содержимого. Для Linux используйте имя своего архива. Команда
`file` должна показать Mach-O arm64 на Mac, ELF x86-64 на Linux.
В `MANIFEST.json` указан состав
конкретной сборки. Инструмент не требует установки в системные каталоги,
доступа администратора, ключа API или подключения к сети.
Версия должна сообщить `3.0.0-dev`, а capabilities — экспериментальный
профиль. Нативная проверка непосредственно на MacBook M5 остаётся
отдельным этапом. Если Mac заблокирует запуск, изучите предупреждение и сведения
о происхождении файла. Сборка не обещает нотариальную проверку Apple;
не отключайте Gatekeeper и не снимайте защитные атрибуты. При отсутствии
достаточных оснований доверять файлу оставьте его закрытым. Самостоятельная
сборка из проверенного исходного кода остаётся альтернативой.

## 2. Первая программа: целочисленная арифметика

В архиве есть `examples/genesis/divrem_demo.dur`:

```c
int quotient(int a, int b) { return a / b; }
int remainder(int a, int b) { return a % b; }
int main() { return quotient(-17, 5) * 10 + remainder(-17, 5); }
```

Здесь `-17 / 5 = -3` (округление к нулю), `-17 % 5 = -2`
(знак остатка совпадает со знаком делимого), поэтому ответ равен **-32**.

```sh
./bin/dur-genesis check examples/genesis/divrem_demo.dur
./bin/dur-genesis run examples/genesis/divrem_demo.dur
./bin/dur-genesis run examples/genesis/divrem_demo.dur --function quotient --arg -17 --arg 5
./bin/dur-genesis run examples/genesis/nested_demo.dur
```

`check` сообщает `OK DURIR 5 i64-checked (3 functions; no machine certification)`.
В отчётах `run` в JSON поле `outcome` должно быть `returned`, а поле
`value` последовательно `"-32"`, `"-3"`, `"4"`. Эти значения представлены
десятичными строками, чтобы не потерять точность 64-битных чисел.

Второй пример проверяет вложенные условные конструкции:

```sh
./bin/dur-genesis run examples/genesis/nested_demo.dur --function classify --arg -20
```

Ответ `"1"`: вычисляется только выбранная ветвь. Попробуйте также
аргументы `-5`, `20`, `7`: ожидаются `2`, `3`, `4`.

## 3. DUR Morph: перенос и восстановление

Создайте отдельную пустую папку для результата. Команды `--out`
создают только новые файлы; если имя занято, операция завершится ошибкой,
не перезаписывая существующее содержимое.

```sh
mkdir morph-output
./bin/dur-genesis ir examples/genesis/divrem_demo.dur --out morph-output/demo.durir
./bin/dur-genesis convert morph-output/demo.durir --to c --out morph-output/demo.c
./bin/dur-genesis convert morph-output/demo.durir --to rust --out morph-output/demo.rs
./bin/dur-genesis convert morph-output/demo.durir --to python --out morph-output/demo.py
```

Это полноценные **редактируемые исходники** поддерживаемого фрагмента,
а не только текстовые представления машинных инструкций.
Для запуска экспорта нужны отдельно установленные инструменты: C11-компилятор
(на Mac — Apple Clang из Xcode Command Line Tools), Rust и/или Python 3.
Установка этих инструментов не требуется для самого Genesis CLI.

```sh
cc -std=c11 -O2 morph-output/demo.c -o morph-output/demo-c
./morph-output/demo-c
rustc --edition 2021 morph-output/demo.rs -o morph-output/demo-rust
./morph-output/demo-rust
python3 morph-output/demo.py
```

У всех трёх программ ожидается `-32`. Команды компиляции и запуск
внешних файлов предназначены только для собственных проверенных примеров.

Сохранённый `.durir` — каноническое представление. Из него можно
восстановить DUR и отдельно сверить неизменённый C/Rust-экспорт:

```sh
./bin/dur-genesis recover morph-output/demo.durir --out morph-output/recovered.dur
./bin/dur-genesis import morph-output/demo.c --from c --ir morph-output/demo.durir --out morph-output/recovered-c.dur
./bin/dur-genesis import morph-output/demo.rs --from rust --ir morph-output/demo.durir --out morph-output/recovered-rust.dur
./bin/dur-genesis run morph-output/recovered.dur
```

Реконструкция сохраняет поддерживаемые операции, но не обязана возвращать
первоначальные комментарии, имена локальных переменных или оформление.
Режим `import` требует точного побайтового совпадения с экспортом; даже
изменение пробелов или комментариев вызовет отказ. Это не криптографическое
доказательство авторства.

Отдельный режим **импорта исходника** не требует метаданных:

```sh
./bin/dur-genesis import-source examples/genesis/import/square.c --from c --out morph-output/from-c.dur
./bin/dur-genesis import-source examples/genesis/import/square.rs --from rust --out morph-output/from-rust.dur
./bin/dur-genesis run morph-output/from-c.dur
./bin/dur-genesis run morph-output/from-rust.dur
```

Ответ в обоих случаях `"49"`. Импорт работает только с ограниченными
подмножествами C и Rust, не запускает входной код; Rust требует явных
проверяемых операций, C рассматривается в определённой стандартом области
выполнения. Импорт Python, произвольных проектов и декомпиляция чужого
машинного кода пока не реализованы.

## 4. Shield и Time Machine

```sh
./bin/dur-genesis shield examples/genesis/divrem_demo.dur --budget 100
./bin/dur-genesis run examples/genesis/divrem_demo.dur --fuel 100 --trace 4096 --out morph-output/trace.json
python3 tools/genesis/time_machine.py show morph-output/trace.json --at 0
python3 tools/genesis/time_machine.py step morph-output/trace.json --at 0
python3 tools/genesis/time_machine.py back morph-output/trace.json --at 1
python3 tools/genesis/time_machine.py find morph-output/trace.json --function main --pc 0 --phase before
```

Shield даёт консервативную оценку числа операций, глубины вызовов,
пиковых размеров стека и локальных слотов. Пустые эффекты и разрешения
относятся к ограниченному IR, а не к изоляции процесса на уровне macOS.
Time Machine показывает записанные снимки стека и локальных переменных
до/после инструкции. `step` и `back` перемещаются по готовому файлу,
не перематывают нативный процесс и не восстанавливают пропущенные снимки.

Проверка ловушки на делении на ноль:

```sh
./bin/dur-genesis run examples/genesis/divrem_demo.dur --function quotient --arg 7 --arg 0 --trace 30 --out morph-output/trap.json
python3 tools/genesis/time_machine.py find morph-output/trap.json --function quotient --pc 2 --phase before
```

В отчёте будет `outcome: trapped`, причина `division_by_zero`.
Для `i64::MIN / -1` и `i64::MIN % -1` причина — `overflow`.
Отчёт о ловушке является нормальным JSON-результатом VM, поэтому
автоматизация должна проверять `outcome`, а не только код выхода CLI.

## 5. Генерация LLVM IR (необязательно)

```sh
./bin/dur-genesis llvm morph-output/demo.durir --target arm64-macos --out morph-output/demo.ll
```

Доступны также `arm64-linux` и `x86_64-linux`. Файл LLVM IR можно
передать внешнему инструментарию LLVM. Одна лишь выдача этого файла
не доказывает корректность нативного машинного кода.
Sentinel поставляется отдельно от самого CLI: он проверяет конкретные
машинные шаблоны в пределах своей модели.

## 6. Sentinel: проверка двух машинных функций

В поставку включена контрольная тройка исходник / канонический IR5 /
ARM64 Mach-O объект, представленный в Base64. Это два отдельных
коротких примера: `quotient` и `remainder`. Для проверки достаточно
Python 3 и доверенного нативного Genesis CLI: объект ARM64 не исполняется
и проверку можно провести даже на Linux x86-64.

В той же папке распакованного архива:

```sh
python3 - <<'PYTHON'
import base64
from pathlib import Path
encoded = Path("tools/genesis/sentinel/fixtures/divrem.macho.b64")
data = base64.b64decode(b"".join(encoded.read_bytes().split()), validate=True)
with Path("morph-output/divrem.o").open("xb") as out:
    out.write(data)
PYTHON

python3 tools/genesis/sentinel/verify_source.py --dur "$PWD/bin/dur-genesis" \
  tools/genesis/sentinel/fixtures/divrem.dur \
  tools/genesis/sentinel/fixtures/divrem.durir morph-output/divrem.o quotient
python3 tools/genesis/sentinel/verify_source.py --dur "$PWD/bin/dur-genesis" \
  tools/genesis/sentinel/fixtures/divrem.dur \
  tools/genesis/sentinel/fixtures/divrem.durir morph-output/divrem.o remainder
```

Команда декодирования создаёт новый файл, не перезаписывая существующий.
При успешной проверке обе JSON-строки сообщат `VERIFIED_LEAF` и
`source_ir_match: true`, с видами доказательства `checked-div` и
`checked-rem` соответственно. Проверены точные машинные тела длиной
48 и 52 байта: на допустимых i64 оба возвращают корректный результат
через выходной указатель, на двух запрещённых случаях (делитель ноль
и MIN/-1) — статус 1 без записи.

`verify_source.py` запускает временную копию выбранного вами доверенного
компилятора для повторного получения IR. Поэтому используется путь к
поставленному CLI, а не неизвестный исполняемый файл. Сопоставление
IR привязывает проверку к выбранному исходнику и компилятору, но не
доказывает корректность самого компилятора или происхождение файла.
Модель предполагает корректный ARM64 ABI и допустимый выходной указатель.
Результат не относится ко всей программе IR5, произвольным инструкциям,
загрузчику или последующей линковке. Неподдержанный шаблон получает
UNVERIFIED; несовпадение исходника с каноническим IR —
SOURCE_IR_MISMATCH. Это не обязательно ошибка компиляции.
[Объяснение и область доказательства](../tools/genesis/sentinel/proof-divrem.md).

## Что поддерживает этот preview

- Знаковый 64-битный `int`; проверяемые `+`, `-`, `*`, унарный минус,
  `/`, `%`; неизменяемые локальные переменные и нерекурсивные вызовы.
- Сравнения в терминальных `if/else` с ветвями, завершающимися возвратом
  либо следующим таким условием. До 16 уровней вложенности.
- Максимум 128 функций, 16 параметров функции, 4096 операций на функцию,
  глубина вызовов до 32. Входной DUR до 64 КиБ, DURIR до 256 КиБ;
  VM принимает ограничение fuel не более миллиона операций, трассу до
  4096 снимков с дополнительным общим лимитом данных.
- Пока нет общего управления памятью, циклов, изменения переменных,
  многопоточности, универсальных типов, системного ввода-вывода,
  полноценного DURchain SDK, GUI Studio и сертификации нативного кода.

Полный список команд: `./bin/dur-genesis --help`.
Архитектурная цель и границы текущего этапа:
[DUR 3.0 Genesis](DUR-3.0-GENESIS-RU.md).

### IR6: побитовые операции

`./bin/dur-genesis run examples/genesis/bitwise_demo.dur` возвращает `11` в сборке IR6. Профили IR1–5 сохранены. Новые ограниченные исходники C/Rust с побитовыми операциями можно импортировать через `import-source`; полный импорт проектов не поддерживается. Sentinel проверяет четыре точных 16-байтовых ARM64 Mach-O шаблона прямых побитовых функций; это не сертификация программы. [Аргумент проверки](../tools/genesis/sentinel/proof-bitwise.md).

### Ограниченный импорт Python (IR6)

```sh
./bin/dur-genesis import-source examples/genesis/import/mask.py --from python --out imported-mask.dur
./bin/dur-genesis run imported-mask.dur
```

Ожидаемое значение `8`. Аннотации `int` задают договорённость об i64, не проверяют произвольные Python-объекты. Только чистые функции, побитовые операции, неизменяемые локальные переменные, ранние вызовы и терминальные сравнения. Обычная Python арифметика, большие числа, модули, внешние действия и циклы отклоняются. Импортер не запускает Python. Новый Sentinel проверяет ограниченные композиции побитовых операций через точную таблицу истинности выбранных машинных инструкций, не всю программу. [Семантика и границы](adr/0242-genesis-python-source-and-bitwise-proof.md).

### Локальный DPM-проект

```sh
./bin/dur-genesis new alpha
./bin/dur-genesis project lock alpha
./bin/dur-genesis project check alpha
./bin/dur-genesis project build alpha
./bin/dur-genesis project run alpha
```

`42` — ожидаемое значение результата VM. Создаётся `project.durir`, не нативный исполняемый файл. Manifest, исходник и IR связаны SHA-256 lock: изменённый или отсутствующий lock блокирует проверку/сборку/запуск. Выходы не перезаписываются. [Ограничения](GENESIS-DPM-LOCAL-PROJECT-RU.md), [отдельный офлайн-разрешитель зависимостей](GENESIS-DPM-OFFLINE-DEPS-RU.md).

### IR7: проверяемые знаковые сдвиги

```sh
./bin/dur-genesis run examples/genesis/shift_demo.dur
./bin/dur-genesis run examples/genesis/shift_demo.dur --function shiftleft --arg 1 --arg 63
./bin/dur-genesis run examples/genesis/shift_demo.dur --function shiftright --arg -1 --arg 64
```

Первый пример возвращает `22`; второй `overflow`, третий `invalid_shift`. VM отличает неверное количество битов и переполнение. Экспорт и нативный ABI используют единый статус арифметической ошибки. [Семантика](adr/0244-genesis-ir7-checked-signed-shifts.md).

### Ленивые логические условия

`&&`, `||` и `!` в конечных `if/else` действуют над сравнениями знаковых
целых. Невычисляемая часть не может вызвать ошибку. Например, в
`x != 0 && 84 / x == 42` деление не выполняется при нуле.

```sh
./bin/dur-genesis run examples/genesis/logical_demo.dur
./bin/dur-genesis run examples/genesis/logical_demo.dur --function andguard --arg 0
./bin/dur-genesis run examples/genesis/logical_demo.dur --function guard --arg 0
./bin/dur-genesis convert examples/genesis/logical_demo.dur --to rust
```

Ответы: `42`, `0`, `21`. В этом примере IR5 из-за деления; логические
операторы разворачиваются в существующее ограниченное дерево ветвлений.
Оно не означает поддержку произвольных булевых переменных/функций или
циклов в Genesis. Восстановление может вернуть эквивалентные вложенные
условия. [ADR 0245](adr/0245-genesis-short-circuit-terminal-conditions.md).

### Явные булевы литералы

```sh
./bin/dur-genesis run examples/genesis/bool_demo.dur
```

Ответ `42`: при `false && ...` пропущено правое выражение, при `true || ...`
тоже. Обе ветви тем не менее проверены до выполнения. Литералы
не означают поддержку самостоятельных булевых переменных в Genesis.

### Тестирование локального проекта

```sh
./bin/dur-genesis new demo-tests
cat > demo-tests/main.dur <<'DUR'
int test_arithmetic(){return 6*7-42;}
int test_guard(){if(false && 1/0>0){return 1;}else{return 0;}}
int main(){return 42;}
DUR
./bin/dur-genesis project lock demo-tests
./bin/dur-genesis project test demo-tests
```

JSON содержит количество успешных и неуспешных тестов и точный расход fuel.
Команда не запускает `main`, не меняет блокировку и не создаёт выходные
файлы. Если тест возвращает ненулевое число либо trap, JSON всё равно
показывает все результаты, а процесс завершится с кодом 1.

### Generic-пример и Go

```sh
./bin/dur-genesis run examples/genesis/generic_demo.dur
./bin/dur-genesis convert examples/genesis/generic_demo.dur --to go --out generic.go
go run generic.go
```

Получится 42. Нужен отдельно установленный Go для исполнения результата,
сам экспорт не требует SDK. В Studio Live Morph Go только отображает
код и не исполняет его. Восстановление generic-примера возвращает
специализированные int-подписи, а не оригинальный шаблон.

## Экспериментальный типизированный IR8

`dur-genesis typed run examples/genesis/typed_demo.dur` даёт 42; `--function flip --arg false` возвращает типизированный Bool. `typed convert ... --to go` экспортирует ограниченный профиль. Явное включение; старые команды и IR1–7 не меняются. См. [ADR 0249](adr/0249-genesis-explicit-typed-scalar-profile.md) и [результаты](GENESIS-PHASE23-EVIDENCE.md). Циклы, общее владение, typed DPM и доказательство машинного кода IR8 пока не реализованы.

### Типизированные локальные проекты (IR8)

```sh
dur-genesis typed new sample
dur-genesis typed project lock sample
dur-genesis typed project check sample
dur-genesis typed project run sample
dur-genesis typed project build sample
```

Команда run возвращает типизированный Int 42. Если нужны тесты, перед
созданием lock добавь в main.dur функцию `int test_ready(){return 0;}`,
затем `dur-genesis typed project test sample`. Все тесты — нуль аргументов,
возвращают int; ноль означает успех. Старый профиль проекта v1 и новый
v2 несовместимы намеренно. Lock фиксирует SHA-256 исходника, манифеста и
IR; не подтверждает авторство. Отдельная настройка исполнения в Studio
выбирает обычный DUR или Genesis IR8 Bool; ошибки не переключают профиль.
Панель тестов проекта Studio пока использует legacy DPM; typed DPM через CLI.
[Спецификация](adr/0250-genesis-typed-project-profile.md).

### Typed Morph: импорт исходника и точное восстановление

```sh
dur-genesis typed import-source examples/genesis/import/typed_bool.c --from c --out sample-c.dur
dur-genesis typed import-source examples/genesis/import/typed_bool.rs --from rust --out sample-rust.dur
dur-genesis typed run sample-c.dur --function flip --arg false
dur-genesis typed ir examples/genesis/typed_demo.dur --out sample.durir
dur-genesis typed convert sample.durir --to go --out sample.go
dur-genesis typed import sample.go --from go --ir sample.durir --out restored.dur
```

Первая команда принимает только ограниченную безопасную C11 Bool-грамматику:
Bool-аргументы, результат, чистые предыдущие функции, const locals,
терминальные условия, логическое отрицание, равенство/неравенство;
`int main(void)` возвращает неотрицательный переносимый int-литерал
0..32767. Обычная C-арифметика, неявное преобразование целого в Bool,
макросы и побочные действия не допускаются.
Rust-фрагмент принимает Bool/i64, явные типы, pure вызовы,
неизменяемые локальные, терминальные if/else, Bool ! и однотипное ==/!=;
i64 литералам требуется суффикс. `fn main()->i64` здесь именно фрагмент,
а не стандартная точка входа исполняемого Rust-приложения.
Точное восстановление работает для неизменённого C/Rust/Python/Go экспорта
и его IR8-файла, а не для произвольных чужих проектов или бинарников.
Произвольные правки и неподдержанные конструкции отклоняются. См. ADR 0251.

### Ленивый Bool-возврат в IR8

```dur
bool guard(bool enabled, int divisor) { return enabled && 1 / divisor > 0; }
bool inverse(bool a, bool b) { return !(a && b); }
```

Пример `examples/genesis/typed_lazy_demo.dur` даёт 42. Если enabled=false,
нулевой divisor не вычисляется; если enabled=true и divisor=0, возникает
ловушка деления на ноль. Формат IR8 прежний, новый синтаксис понижает
выражение до терминального дерева ветвлений. Ленивые выражения в аргументах
вызова, локальных переменных или операндах сравнения пока отклоняются.
Строгий импорт ограниченных C/Rust Bool-фрагментов теперь принимает
&&/|| в терминальном Bool-возврате и условии. [ADR 0252](adr/0252-genesis-terminal-lazy-bool-returns.md).

### Phase27: Python, Go и первое типизированное generic-правило

```sh
dur-genesis typed import-source examples/genesis/import/typed_bool.py --from python --out sample-py.dur
dur-genesis typed import-source examples/genesis/import/typed_bool.go --from go --out sample-go.dur
dur-genesis typed run sample-go.dur --function flip --arg false
dur-genesis typed run examples/genesis/typed_generic_demo.dur
```

Первая ограниченная специализация выбирается явно (`select_value::<bool>`
или `select_number::<int>`). Для одного шаблона разрешён ровно один
конкретный тип. Исходный generic проверяется до преобразования, конкретная
программа проверяется снова. Формат IR8 прежний, результат примера 42.
Нет общей системы generics/traits; нет произвольных библиотек Python/Go.
В Studio теперь есть отдельная панель Typed Import: выберите исходник
или точный экспорт и соответствующий IR8-файл. Восстановленный DUR
показывается отдельно и не выполняется и не заменяет открытый файл.
См. [ADR 0253](adr/0253-genesis-typed-scalar-specialization-and-imports.md).

### Phase28: два явных типа одного шаблона и типизированный Python int

```sh
dur-genesis typed run examples/genesis/typed_multi_generic_demo.dur
dur-genesis typed import-source examples/genesis/import/typed_i64.py --from python --out sample-i64.dur
dur-genesis typed run sample-i64.dur
```

Оба примера возвращают 42. Один generic-шаблон теперь допускает явные
вызовы под Bool и i64 одновременно. Для двух типов используются конкретные
имена `choose__genesis_bool` и `choose__genesis_i64`; единственный тип
сохраняет прежнее имя. Это не полноценные generics. Python-импорт принимает
явно аннотированные `int`/`bool`, сравнения и побитовые операции; арифметика
с неизвестным в момент импорта результатом или выходом за i64 отклоняется.
Studio показывает канонический IR8 и LLVM-текст для трёх фиксированных
архитектурных целей, не запускает код и не сертифицирует машинный код.
[ADR 0254](adr/0254-genesis-multiple-scalar-instances-and-python-i64.md).

### Phase29: вложенная явная специализация, Go int64, сохранение IR8/LLVM

```sh
dur-genesis typed run examples/genesis/typed_nested_generic_demo.dur
dur-genesis typed import-source examples/genesis/import/typed_i64.go --from go --out sample-go-i64.dur
dur-genesis typed run sample-go-i64.dur
```

Оба примера возвращают 42. Один generic-шаблон теперь может вызывать
другой с явным конкретным Bool/i64, не с зависимым `<T>`. Для Go доступны
явные `int64` и Bool, знаковые сравнения, побитовые операции и статически
безопасная арифметика; динамический wrap, сдвиги, деление отклоняются.
В Studio после успешного просмотра можно явно сохранить `.durir` или `.ll`
в новый файл через Save As, существующий файл не заменяется. Sentinel L4
проверяет все входы ограниченной чистой Bool-функции и её ацикличных
Bool-вызовов. Это не сертификат машинного кода.

### Phase30: типизированный проект из нескольких файлов и импорт C/Rust

Создай три файла `dur.project`, `main.dur`, `lib.dur` в одной папке:

```text
DURPROJECT 3
name sample
version 0.1.0
profile typed
entry main.dur
module lib.dur
```

```dur
// main.dur
int main(){return answer();}
```

```dur
// lib.dur
int answer(){return 42;}
int test_answer(){return answer()-42;}
```

```sh
dur-genesis typed project lock .
dur-genesis typed project check .
dur-genesis typed project run .
dur-genesis typed project test .
dur-genesis typed project build .
dur-genesis typed import-source examples/genesis/import/typed_i64.c --from c --out sample-c.dur
dur-genesis typed import-source examples/genesis/import/typed_i64.rs --from rust --out sample-rust.dur
```

Проект возвращает 42, тест проходит. До семи явно перечисленных модулей
с общей виртуальной областью имён; исходные хеши блокируются, незаявленные
файлы не читаются. Это не полноценная система модулей. C/Rust импортируют
строго ограниченные signed i64 операции; динамическая потенциально опасная
арифметика отклоняется. В Studio из IR8 можно выбрать функцию и перейти
к её диапазону в текущем исходнике без изменений.

### Phase31: неизменяемые кортежи, статические операции и состав проекта

```sh
dur-genesis typed run examples/genesis/typed_tuple_demo.dur
dur-genesis typed import-source examples/genesis/import/typed_static_ops.go --from go --out static-go.dur
dur-genesis typed import-source examples/genesis/import/typed_static_ops.rs --from rust --out static-rust.dur
dur-genesis typed run static-go.dur
dur-genesis typed run static-rust.dur
dur-genesis typed project inventory .
```

Первые примеры возвращают 42. Локальный `Tuple<int,bool>` содержит две
неизменяемые скалярные ячейки; `x.0` и `x.1` читают поля. Неиспользуемое
поле всё равно вычисляется и может вызвать ловушку. Никаких кортежей в ABI,
heap и общей системы владения пока не заявлено. Go/Rust статические `/`, `%`,
`<<`, `>>` принимаются лишь с доказуемо допустимыми i64 операндами. Inventory
показывает фактический состав и хеши уже заблокированного typed проекта.

### Phase32: вложенные кортежи, локальные значения, Sentinel

```sh
dur-genesis typed run examples/genesis/typed_nested_tuple_demo.dur
dur-genesis typed import-source examples/genesis/import/typed_local_witness.go --from go --out local-go.dur
dur-genesis typed import-source examples/genesis/import/typed_local_witness.rs --from rust --out local-rust.dur
dur-genesis typed run local-go.dur
dur-genesis typed run local-rust.dur
```

Все три примера возвращают 42. Вложенные неизменяемые кортежи содержат до
трёх уровней и 32 скалярных листьев; обращение `pair.0.1` читает лист,
все поля вычисляются в написанном порядке. Morph использует доказуемые
значения ранее объявленных локальных i64 только для допуска операций, не
выбрасывая их из IR. Studio показывает содержимое выбранного исходника
из проверенного состава DPM; изменение любого файла делает снимок
устаревшим. Sentinel L4/L5 в этой фазе ограничен независимыми узкими
профилями, не сертификацией всех программ.
