# Typed multi-instantiation and expanded Python source import

Run against pinned trusted exact candidates:

```sh
python3 tools/genesis/qa/acceptance25.py --dur /path/new/dur-genesis \
  --reference /path/phase27/dur-genesis --rustc /path/rustc --go /path/official/go \
  --report typed-multi-python.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance25.py'
```

The independent generic oracle covers 278 inputs across Bool and signed i64 boundary cases. Three shared one-parameter templates are instantiated at both types and produce separate deterministic concrete symbols (`__genesis_bool`, `__genesis_i64`); handwritten concrete source must independently lower to exactly the same function signatures, instructions and order (source locations ignored). Source, canonical IR, handwritten concrete source and recovered source are executed; direct generated function names are compared with the wrapper oracle. Existing single-type specialization retains exact preceding source/IR/VM/export bytes. Tests reject inferred/wrong/unused/recursive/nested/nonparametric specialization, source/generated collisions, overlong generated names and validate 127 admitted versus 129 rejected concrete functions. The deliberate template mutation reverses pick arms in both instantiated types, changing exactly 223 vector indices and no other results.

Actual host C/Rust/CPython/Go code from generic exports is compiled/executed with previously qualified `trinity_ir8.py` transport adapters; the oracle, data and independent monomorph are defined here. `--skip-native` explicitly omits these export execution lanes, and omitting `--go` omits Go; neither means they passed. This does not claim machine verification or unrestricted generics.

The expanded typed Python source-only lane uses 2,524 independently authored vectors across signed limits, bitwise precedence, all six Int comparisons, mixed Bool/Int calls and local declarations, terminal lazy Bool/Int selection, safe literal arithmetic, and main return expressions. Actual isolated CPython executes unchanged handwritten source bodies plus a trusted driver, independently of imported code. Typed VM runs imported source, canonical IR and recovered source; recovered IR must have identical structure. The mutation changes a bitwise AND to OR, producing exactly 106 changed vector indices across direct and dependent calls. Dynamic arithmetic, shifts, division/remainder, conversions, truthiness, implicit/mismatched types, chained comparisons and unsafe intermediate literal overflow are explicitly rejected without native execution. Previously admitted Bool-only Python source rendering, old wire and exports remain byte-identical to the preceding compiler.

The report records compiler SHA256 hashes, named assertions and per-route values/discrepancies. Finite qualification only; it is not a general equivalence proof, security certification, or proof of arbitrary Python int semantics. Only trusted local fixtures are executed.

Optional supplementary native re-export lane: `python3 tools/genesis/qa/acceptance25_python_exports.py --dur PATH --rustc RUSTC --go GO --report NEW_JSON`. It selects 47 representative mixed Python input rows (every function, boundary/midpoint, first/last mutation witnesses) and executes C/Rust/Go/CPython exports of the imported IR, requiring exactly four changed indices in each mutated target and no unexpected differences. These observations are separate from the complete source-import corpus above.

For subsequent regressions against a reference that already supports both features, pass `--reference-supports-features`. This explicitly compares the prior accepted mixed Python import bytes and dual-instantiation canonical wire/VM/Morph bytes, rather than expecting rejection. The historical Phase28 comparison against Phase27 retains the original no-flag refusal mode.

In Phase29 mode (`--reference-supports-features`), the former refusal for a concrete `id::<int>` call from within another template is now tested as a narrowly admitted positive case. The exact Phase28 predecessor must still reject it, while the Phase29 candidate returns 42 from source, canonical IR and recovered source. The other historical generic refusal cases remain unchanged.

For the later two-independent-scalar-parameter extension, the historical two-parameter refusal remains capability-gated. A candidate advertising the new explicit profile must return 42 from source, canonical IR and recovered source. A prior supporting reference must match bytes and result; a prior unsupported reference must reject. Three type parameters remain refused.
