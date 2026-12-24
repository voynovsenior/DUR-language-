# Typed Python/Go source-only import: independent finite qualification

```sh
python3 tools/genesis/qa/acceptance24.py --dur /path/new/dur-genesis \
  --reference /path/phase26/dur-genesis --go /path/official/go \
  --report typed-foreign.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance24.py'
```

This qualification uses handwritten source templates and a separately handwritten Boolean truth oracle. Each Python/Go template has 89 finite vectors over Bool parameter combinations, calls, equality/inequality, grouped comparisons, native operator precedence, lazy return/condition, immutable locals, multiline Go semicolon insertion, and bounded Int main. The source-only importer must produce identical stdout/file output without modifying source or overwriting existing output; canonical IR8 recovery must preserve signature and operation structure ignoring only source ranges. Actual trusted CPython (`-I`) and Go programs are compiled/executed, with Go offline local-toolchain settings and no dependency resolution. Python function bodies remain byte-identical; Go's fragment main is renamed only in the native driver and a standard `fmt` import/driver is added because hosted Go main cannot return `int64`. Typed VM source, canonical IR, and restored source must match the independent oracle and native observations by exact type/value, not Python's permissive `True == 1`.

The negative-control mutation removes the inversion in `flip`; exactly eight indices per language must change (including dependent functions and main) and no unrelated result may change. Nine signed `int64` edge literals, including exact MIN/MAX, are exercised through actual native original main fragments plus all three imported VM paths. Unsupported/malformed foreign constructs are passed only to the importer, never executed, and must fail closed with no output/source mutation. The exact predecessor executable must reject new typed source languages; previous C and Rust source-only output, canonical IR, VM and Morph exports remain byte-identical, and old untyped Python and Go boundaries are unchanged.

These are finite source-import and behavioral checks on the host. They do not prove general program equivalence, certify machine code, execute arbitrary foreign input, or imply unrestricted Python/Go language support. The report pins both compiler SHA256 hashes and separates observations from named assertion counts.
