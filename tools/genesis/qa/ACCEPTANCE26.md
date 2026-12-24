# Mixed typed Go source-only import: independent finite qualification

```sh
python3 tools/genesis/qa/acceptance26.py --dur /path/new/dur-genesis \
  --reference /path/phase28/dur-genesis --rustc /path/rustc --go /path/official/go \
  --report typed-mixed-go.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance26.py'
```

The independent handwritten oracle covers 3,338 finite combinations of signed i64 boundary inputs and Bool flags. It uses Go's actual precedence (unary `^`, multiplicative `&` and `&^`, additive left-associative `|` and `^`, then comparisons and lazy logic), mathematical signed bitwise complement (`-x-1`), bit-clear, all six Int comparisons, mixed typed calls and local declarations, terminal lazy Bool/Int control, safe literal arithmetic and exact MIN/MAX. The source-only importer must return identical stdout/file output without modifying source or overwriting existing output. Canonical IR8 recovery must preserve signature and operation structure ignoring only ranges. Actual trusted Go original source is compiled and executed using the previously qualified offline native adapter: Go fragment main alone is renamed and a standard `fmt` driver is added; all original typed function bodies remain unchanged. Typed VM runs imported source, canonical IR, and restored source. The deliberate mutation replaces one mask AND with OR, requiring exactly 106 changed input indices and no unexpected results across all four routes.

A deterministic 57-vector representative corpus includes every function, boundary/midpoint, first/last mutation witnesses. Actual C/Rust/Go/CPython exports of that same imported IR are compiled/executed with prior qualified transport adapters, requiring four expected changed indices per target in the mutation, no other differences. `--skip-reexports` explicitly omits these four re-export routes, not native original Go.

Rejected source fixtures are never compiled/executed. They enforce absence of dynamic/wrapping arithmetic (even neutral operations), unsafe literal intermediate overflow even if a final constant would fit in Go, division/remainder/shifts, implicit conversions/truthiness, mixed types, lazy-expression misuse, unsupported syntax and effects. Prior accepted Bool-only Go, mixed Python, and dual-instantiation source/import, wire, VM and Morph outputs are compared byte-for-byte against the exact predecessor. This is finite differential testing of the admitted source subset on the host, not arbitrary Go semantics, formal proof, or security certification.

For subsequent regressions against a reference that already supports mixed typed Go, pass `--reference-supports-mixed-go`. This explicitly checks byte-identical prior source-import output, canonical IR, VM report and C/Rust/Python/Go exports. The historical Phase29 comparison against Phase28 retains the original no-flag refusal mode.

For candidates with newly admitted literal-only division/remainder/shift operations, pass `--candidate-supports-static-go`. The four formerly refused constant fixtures become explicit positive native Go + source/IR/recovered VM checks; dynamic arithmetic/shift refusal cases remain unchanged. The previous reference must refuse those four unless `--reference-supports-static-go` is explicitly supplied, in which case its exact import/wire/VM/Morph bytes are compared instead. Phase31 uses `--reference-supports-mixed-go --candidate-supports-static-go`, preserving historical Phase29/30 commands.
