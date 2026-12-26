# The DUR Book

[Практический справочник Genesis Core (Phase77–78, проверенные примеры, самокомпиляция)](GENESIS-CORE-RU.md) · [введение Genesis IR8 (Phase61)](GENESIS-RU.md). Ниже — историческая проектная книга.
All examples beyond the small integer interpreter are proposed syntax.
## 1. Hello world
```c
import std.io;
int main() { io.println("Hello, DUR!"); return 0; }
```
## 2. Variables and loops
```c
mut int sum = 0;
for (int i in 0..10) { sum += i; }
```
## 3. Functions
```c
int add(int a, int b) { return a+b; }
```
## 4. Data
```c
struct User { uint64 id; string name; }
User u = User { id: 1, name: "DUR" };
```
## 5. Ownership
```c
own Buffer a = Buffer.new(1024)?;
own Buffer b = move a;
```
After move, a is invalid. ref permits reading; mut ref permits exclusive mutation.
## 6. Errors
```c
Result<string, FileError> read_config(ref FileCapability fs) {
    string data = fs.read("config.dur")?;
    return Ok(data);
}
```
Match Result and Option exhaustively; no null.
## 7. Collections
Use T[N], Vec<T>, Map<K,V>, Set<T>; bounds checked. Prefer get() when an index may be absent.
## 8. Security
Request explicit capabilities; never assume filesystem/network access. Deterministic contracts cannot access ambient I/O.
## 9. Tooling (planned)
dur new/build/run/check/test/fmt/lint/audit/doc/package/publish. Current interpreter: cargo run -- examples/main.dur.
Read the [reference](../specifications/LANGUAGE.md) for precise rules.
