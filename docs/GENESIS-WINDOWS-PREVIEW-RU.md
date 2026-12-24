# DUR 3.0 Genesis — портативная версия для Windows x64

**Экспериментальная сборка 3.0.0-dev, IR1–IR6. Не стабильный релиз и не установщик.**
Предназначена для 64-битной Windows на Intel/AMD; Windows ARM64 и 32-битная
Windows не входят в этот выпуск. Архив содержит самостоятельный CLI
`bin/dur-genesis.exe`, документацию и примеры. Он не устанавливает DUR Studio,
не меняет PATH, реестр, системные настройки и существующие версии DUR.

Используйте только архив конкретного коммита, прошедшего нативную CI-проверку
Windows. Пока такая проверка не завершена успешно, файл считается кандидатом,
а не проверенной поставкой. Это не гарантия работы на каждой версии Windows
или совместимости со всеми программами DUR 2.x.

## 1. Скачать и проверить ZIP

В паре файлов должны быть:
- `DUR-Genesis-3.0.0-dev-Windows-x64.zip`;
- `DUR-Genesis-3.0.0-dev-Windows-x64.zip.sha256`.

Скачайте оба из одного доверенного источника. Откройте PowerShell без
повышения прав. Перейдите к месту скачивания, например:

```powershell
Set-Location -LiteralPath (Join-Path $HOME 'Downloads')
$name = 'DUR-Genesis-3.0.0-dev-Windows-x64.zip'
$archive = (Get-Item -LiteralPath $name -ErrorAction Stop).FullName
$checksum = Get-Content -LiteralPath ($archive + '.sha256') -Raw -ErrorAction Stop
$pattern = '\A([0-9a-fA-F]{64})[ \t]+' + [regex]::Escape($name) + '(?:\r?\n)?\z'
$expected = [regex]::Match($checksum, $pattern)
if (-not $expected.Success) { throw 'Invalid checksum file' }
$actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256 -ErrorAction Stop).Hash
if ($actual -ne $expected.Groups[1].Value) { throw 'SHA-256 mismatch; do not run' }
'OK: SHA-256 matches'
```

При любой ошибке не продолжайте запуск и повторно скачайте пару файлов.
SHA-256 подтверждает совпадение с опубликованной суммой, но не заменяет
доверенную цифровую подпись издателя.

## 2. Распаковать в новый каталог

```powershell
$dest = Join-Path $HOME 'Downloads\DUR Genesis Preview'
if (Test-Path -LiteralPath $dest) { throw 'Choose a new, empty destination' }
New-Item -ItemType Directory -Path $dest -ErrorAction Stop | Out-Null
Expand-Archive -LiteralPath $archive -DestinationPath $dest -ErrorAction Stop
Set-Location -LiteralPath $dest
Get-Content -LiteralPath '.\MANIFEST.json' -Raw | ConvertFrom-Json
.\bin\dur-genesis.exe --version
.\bin\dur-genesis.exe capabilities
```

Проверьте поля `platform: Windows-x64`, `version: 3.0.0-dev` и коммит
в манифесте. Команда версии должна назвать экспериментальные IR1–IR6.
Для запуска не нужны права администратора, API-ключ или сеть.

У предварительной сборки может отсутствовать доверенная подпись
Authenticode. Если Windows Defender или SmartScreen заблокирует неизвестный
файл, изучите предупреждение и подтвердите происхождение файла через
доверенный релиз. Не отключайте Defender/SmartScreen, не меняйте политики
безопасности и не снимайте защитные атрибуты. При сомнениях оставьте файл
закрытым; сборка самостоятельно проверенного кода — отдельная альтернатива.

## 3. Проверить шесть профилей Genesis

В папке архива выполните:

```powershell
$examples = @(
    'morph_demo.dur',
    'calls_demo.dur',
    'branch_demo.dur',
    'nested_demo.dur',
    'divrem_demo.dur',
    'bitwise_demo.dur'
)
foreach ($example in $examples) {
    $source = Join-Path '.\examples\genesis' $example
    .\bin\dur-genesis.exe check $source
    if ($LASTEXITCODE -ne 0) { throw 'Genesis check failed' }
    .\bin\dur-genesis.exe run $source
    if ($LASTEXITCODE -ne 0) { throw 'Genesis run failed' }
}
```

Ожидаемые результаты `value` в JSON:

| Профиль | Пример | Результат |
|---|---|---:|
| IR1 | `morph_demo.dur` | 42 |
| IR2 | `calls_demo.dur` | 49 |
| IR3 | `branch_demo.dur` | 42 |
| IR4 | `nested_demo.dur` | 4 |
| IR5 | `divrem_demo.dur` | -32 |
| IR6 | `bitwise_demo.dur` | 11 |

В IR5 частное округляется к нулю, остаток сохраняет знак делимого;
в IR6 добавлены знаковые побитовые `& | ^ ~`. Прямой вызов функции
с аргументами также доступен:

```powershell
.\bin\dur-genesis.exe run .\examples\genesis\divrem_demo.dur --function quotient --arg -17 --arg 5
.\bin\dur-genesis.exe run .\examples\genesis\divrem_demo.dur --function quotient --arg 7 --arg 0
```

Первый отчёт имеет `outcome: returned` и `value: "-3"`. Второй имеет
`outcome: trapped` и причину `division_by_zero`. Ловушка VM — нормальный
структурированный отчёт, поэтому всегда проверяйте `outcome`, а не только
код завершения процесса.

## 4. Morph — получить исходники C/Rust/Python

Следующие шаги используют отдельную папку, избегая перезаписи файлов.
CLI с параметром `--out` отказывается заменять существующий файл.

```powershell
New-Item -ItemType Directory -Path '.\morph-output' -ErrorAction Stop | Out-Null
.\bin\dur-genesis.exe ir .\examples\genesis\bitwise_demo.dur --out .\morph-output\demo.durir
.\bin\dur-genesis.exe convert .\morph-output\demo.durir --to c --out .\morph-output\demo.c
.\bin\dur-genesis.exe convert .\morph-output\demo.durir --to rust --out .\morph-output\demo.rs
.\bin\dur-genesis.exe convert .\morph-output\demo.durir --to python --out .\morph-output\demo.py
.\bin\dur-genesis.exe recover .\morph-output\demo.durir --out .\morph-output\recovered.dur
.\bin\dur-genesis.exe run .\morph-output\recovered.dur
```

Полученные исходники можно читать и редактировать. Для запуска их
отдельно нужен соответствующий инструмент. Например, если на Windows уже
установлены GCC/MinGW-w64, Rust с действующим нативным toolchain и
Python 3, а команды доступны в PATH:

```powershell
gcc -std=c11 -O2 .\morph-output\demo.c -o .\morph-output\demo-c.exe
if ($LASTEXITCODE -eq 0) { .\morph-output\demo-c.exe }

rustc --edition 2021 -O .\morph-output\demo.rs -o .\morph-output\demo-rust.exe
if ($LASTEXITCODE -eq 0) { .\morph-output\demo-rust.exe }

python .\morph-output\demo.py
```

В каждом случае ожидается `11`. Если Python доступен через launcher,
можно вместо последней команды использовать `py -3 .\morph-output\demo.py`.
Для самого DUR CLI ни GCC, ни Rust, ни Python не требуются. Никакой из
этих инструментов данный архив автоматически не устанавливает.
Запускайте только собственные проверенные программы.

Точный обратный импорт неизменённого C/Rust использует сохранённый IR:

```powershell
.\bin\dur-genesis.exe import .\morph-output\demo.c --from c --ir .\morph-output\demo.durir --out .\morph-output\from-export-c.dur
.\bin\dur-genesis.exe import .\morph-output\demo.rs --from rust --ir .\morph-output\demo.durir --out .\morph-output\from-export-rust.dur
```

Отдельный ограниченный импорт поддерживаемых исходников C/Rust возможен
без метаданных:

```powershell
.\bin\dur-genesis.exe import-source .\examples\genesis\import\square.c --from c --out .\morph-output\from-c.dur
.\bin\dur-genesis.exe import-source .\examples\genesis\import\square.rs --from rust --out .\morph-output\from-rust.dur
.\bin\dur-genesis.exe run .\morph-output\from-c.dur
.\bin\dur-genesis.exe run .\morph-output\from-rust.dur
```

Ожидаются два результата `49`. Изменённый экспорт или произвольный
проект не подменяют канонический IR. Импорт Python, произвольных
приложений и настоящая бинарная декомпиляция не поддерживаются.

## 5. Shield и Time Machine

```powershell
.\bin\dur-genesis.exe shield .\examples\genesis\divrem_demo.dur --budget 100
.\bin\dur-genesis.exe run .\examples\genesis\bitwise_demo.dur --trace 4096 --out .\morph-output\trace.json
python .\tools\genesis\time_machine.py show .\morph-output\trace.json --at 0
python .\tools\genesis\time_machine.py step .\morph-output\trace.json --at 0
python .\tools\genesis\time_machine.py back .\morph-output\trace.json --at 1
```

Shield оценивает ресурсы ограниченного чистого IR, а Time Machine
просматривает записанную трассу VM. Это не песочница Windows, нативный
отладчик процессов или обратимое исполнение живой программы.

Команда `llvm` может сформировать IR для предусмотренных целей
`arm64-macos`, `arm64-linux`, `x86_64-linux`; она не производит
нативный PE/EXE Windows. Нативный EXE компилятора Genesis и возможность
собрать экспорт C/Rust не означают, что LLVM-бэкенд уже имеет Windows-цель.

**Sentinel:** проверка соответствия исходника машинному шаблону через
`verify_source.py` использует POSIX-процессы и в Windows-предпросмотре
не поддерживается. Не запускайте её в этой среде и не считайте
Windows EXE проверенным Sentinel. Узкая машинная модель Sentinel для
ARM64 Mach-O и нативный Windows preview — разные области проверки.
Общая машинная сертификация IR6 не реализована.

## 6. Удаление

Закройте процессы Genesis, запущенные в PowerShell. Портативные файлы
можно убрать как обычную папку через Проводник после сохранения своих
исходников и экспортов. Другие версии языка не затрагиваются.

Список доступных команд: `.\bin\dur-genesis.exe --help`.
В архиве лежит общий Genesis Quickstart для macOS/Linux; на Windows
ориентируйтесь именно на это руководство. Архитектурный план
`docs/DUR-3.0-GENESIS-RU.md` находится в исходном репозитории.
