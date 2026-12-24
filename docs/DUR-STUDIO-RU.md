# DUR Studio

Графическая среда для экспериментального DUR: проект, редактор и вывод программы в одном окне. Компилятор байт-кода и виртуальная машина входят в поставку. Экспериментальный генератор нативного кода `dur-native` — отдельный инструмент и в эти ZIP не входит.

## Скачать и запустить

1. На странице [DUR Studio 0.1.0 Alpha 1](https://github.com/voynovsenior/DUR-language-/releases/tag/dur-studio-v0.1.0-alpha.1) раскройте **Assets**. Ссылка заработает после успешной сборки и публикации.
2. Выберите ZIP для вашего компьютера:

   | Компьютер | Окончание имени архива |
   |---|---|
   | Mac с Apple Silicon (в том числе M5) | `macOS-arm64.zip` |
   | Mac с Intel | `macOS-x64.zip` |
   | Windows на Intel/AMD, 64-разрядная | `Windows-x64.zip` |

3. Распакуйте ZIP полностью и откройте папку **DUR Studio**. На Mac запустите **DUR Studio.app**, на Windows — **DUR Studio.exe**. Не запускайте Windows-приложение прямо из ZIP и не отделяйте EXE от его файлов.
4. Откройте **example/hello.dur** и нажмите **Запустить**. В консоли должен появиться результат **42**. Для работы не нужны интернет, Node.js, Python или Rust.

Не скачивайте автоматически добавленные архивы **Source code**, если нужен готовый редактор. **SHA256SUMS.txt** содержит контрольные суммы трех прикладных архивов.

## Подписи и ограничения альфы

Архивы публикуются только после тестов на трех соответствующих платформах: распаковка ZIP, проверка и запуск программы встроенным компилятором и проверка кнопки **Запустить** в окне приложения. Это не гарантирует работу на каждой версии операционной системы. macOS-приложение имеет ad-hoc-подпись для проверки целостности, но не Developer ID и не нотарификацию Apple. Windows-приложение не имеет подписи DUR Authenticode. Если системная политика блокирует запуск, не отключайте защиту.

DUR находится в разработке: опубликованная альфа поддерживает только реализованное подмножество языка.

## Тесты локального Genesis-проекта (Phase21 Preview)

Открой панель тестов, выбери папку `example/studio-dpm-demo` в распакованном
архиве и явно нажми запуск. Нативный диалог выбирает папку; редактор не
передаёт произвольный путь или команду. Программа использует встроенный
Genesis CLI. Показаны число пройденных/непройденных, значение или ловушка,
расход fuel каждого теста. При ошибке lock, несовместимых функциях или
несохранённом редакторе запуск отклоняется. Закрытие/отмена очищают старый
результат. Не запускает тест автоматически, не меняет файлы и не
пересоздаёт dur.lock. Это не полноценное управление зависимостями.

### Explicit typed IR8 Live Morph

The Live Morph profile selector routes C/Rust/Python/Go to an explicit typed CLI allowlist when selected. Legacy Run/DPM unchanged; no implicit fallback. Local real Electron Linux smoke `ok:genesis-ir8` passed. Native packaging must pass the same extracted-app smoke; no native stage23 result yet. [Evidence](GENESIS-PHASE23-EVIDENCE.md).

### Typed execution in Phase24

An explicit execution selector selects ordinary DUR or Genesis IR8 Bool
for Check/Run, including shortcuts. Typed Run uses the fixed nullary i64
main with bounded fuel and output, reports typed traps and never falls
back to legacy. The selected profile is visible in the transcript. The
older DPM UI still tests legacy projects; typed project commands are CLI
only. Native packager requires the real extracted-app marker
`ok:genesis-ir8-run`; Linux GUI testing is not macOS/Windows qualification.

### Phase25 typed DPM panel

The project-test panel now explicitly selects Legacy IR1–7 or Typed IR8
before selecting a directory. Changing profile invalidates the selection;
the main process binds the selected canonical directory to that profile and
invokes only the corresponding fixed CLI test command. No fallback or
project writes; stale results, cancellation and cross-profile lock mismatch
are rejected. Preview includes two genuinely locked 2/2 demos with
appropriate profile selectors. Native package requires marker
`ok:genesis-typed-dpm`. Typed source import is currently CLI only.

### Phase27: explicit Typed Import

A separate read-only panel allows either bounded typed source-only import
(C/Rust/Python/Go) or the exact unchanged generated source plus canonical
IR8 sidecar. Native file dialogs choose the paths independently; no renderer
path authority, no interpreter execution, no editor overwrite, no fallback.
Input is snapshotted from bounded regular files, source <=64 KiB, metadata
target <=2 MiB in Studio, sidecar <=256 KiB, output <=64 KiB, fixed CLI and
timeout. Closing/cancelling invalidates stale results. Native packager now
requires marker `ok:genesis-typed-import`. A Windows independent DPM test
fixture uses async canonical path just like the main/core; no production
path guard was loosened. Native rerun required.

### Phase28: read-only IR8 / LLVM inspection

Select the inspection mode and explicitly request a view of the current
buffer snapshot. IR8 is canonical checked wire; LLVM text supports fixed
arm64-macos, arm64-linux, x86_64-linux targets. The view is read-only,
separate from the editor, and does not compile to native code or execute it.
Invalid input or stale snapshots clear the result. Native package requires
`ok:genesis-ir8-inspect`; earlier smoke gates remain mandatory.

### Phase29: explicit Save As for inspected IR8 or LLVM

After successful inspection, click Save As and select a new `.durir` or
`.ll` file. The main process saves the actual retained immutable compiler
output, not untrusted renderer text. Existing destinations are refused even
if the chooser permits selecting them; stale, changed, invalid or cancelled
results are not saved. No source editor modification or execution. Native
package requires `ok:genesis-ir8-save` in addition to prior checks.

### Phase30: IR8 function range navigation

Inspect IR8 for the active buffer, select a function range in the inspector,
and press the explicit source selection button. Compiler byte offsets are
validated and mapped to UTF-16 editor coordinates in the retained snapshot;
non-ASCII, emoji and normalized newlines are handled. Stale/invalid or LLVM
inspection has no selectable ranges. This does not resolve separate files
in a multi-source project, change text, or execute code. Native package
requires `ok:genesis-ir8-spans` plus previous gates.

### Phase31: typed DPM inventory

For an explicitly selected typed locked project, click the inventory action
in the DPM panel. The UI displays a strictly validated bounded canonical
compiler JSON report: exact v2/v3 manifest, IR8 and lock digests plus ordered
source basenames and hashes. No read of unlisted files, execution or writes;
stale/missing lock, dirty/profile-changed selections and malformed output
are rejected. This is not a trusted signature, installer, or filesystem
security sandbox. Native package requires `ok:genesis-dpm-inventory` plus
all previous verification gates.
