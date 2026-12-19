# DUR Language

> A C-inspired, security-first systems language for DUROS and DURchain.

**Open source · Rust implementation · Experimental alpha**

DUR aims to combine explicit ownership, static typing and capability-based security with familiar C-style syntax.

```c
int main() {
    int a = 6;
    int b = 7;
    return a * b;
}
```

## Documentation
- [Language reference](specifications/LANGUAGE.md)
- [Grammar draft](specifications/GRAMMAR.ebnf)
- [Memory and security model](specifications/SECURITY-MODEL.md)
- [DVM and compiler architecture](specifications/COMPILER.md)
- [DUR с нуля: учебник и практикум на русском](book/ru/README.md) · [PDF](book/ru/DUR-uchebnik.pdf) · [ZIP с примерами](book/ru/DUR-primery.zip)
- [The DUR Book · early specification sketches](book/README.md)
- [Roadmap](ROADMAP.md)
- [Codex instructions](AGENTS.md)
- [License](LICENSE)

## Try the existing alpha
```sh
cargo test
cargo run -- examples/main.dur
```
Expected output: 42. The existing Rust implementation is a small interpreter, not a complete compiler. Most documented features are proposed, not implemented. No security audit has been completed.
