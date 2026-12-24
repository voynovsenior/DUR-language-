# Signed typed C/Rust source import and typed multi-source DPM v3

```sh
python3 tools/genesis/qa/acceptance27.py --dur /path/new/dur-genesis \
  --reference /path/phase29/dur-genesis --rustc /path/rustc --go /path/official/go \
  --report typed-c-rust-dpm.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance27.py'
```

The independently handwritten oracle covers 1,387 finite signed i64/Bool input combinations in each language: bitwise complement/AND/OR/XOR, bit-clear expression, C/Rust precedence, six signed comparisons, mixed typed calls and immutable locals, bounded literal-only arithmetic with exact MIN/MAX, terminal lazy conditions and return values. Native original C and Rust are compiled/executed (C11 UBSan fatal and strict warnings except intentionally unparenthesized precedence style; Rust checked overflow). The fragment `main` declaration alone is renamed for native hosted executable use; original typed function bodies remain unchanged. The typed source-only importer must return identical stdout/file output without modifying source or overwriting existing output; imported source, canonical IR8, and restored source must match actual native original and independent oracle by exact type/value. Every mutated source changes one mask AND to OR, producing exactly 64 expected changed vector indices per language and no unexpected results.

A deterministic 54-row representative subset includes every function and first/last mutation witnesses. Actual C/Rust/Go/CPython exports of that same imported IR are compiled/executed with previously qualified transport adapters. The mutant must change exactly four selected indices per target. `--skip-reexports` explicitly omits these four re-export routes, not native original C/Rust.

Source refusals check unsafe/dynamic wrapping arithmetic, unsafe literal intermediate overflow even if a final mathematical result would fit, unsupported division/remainder/shifts/casts/unsigned or other widths, mixed types, truthiness and lazy misuse. Rejected samples are never compiled or executed. Prior Bool-only C, prior Rust typed source and native source-only output/IR/VM/export bytes remain exact against the preceding binary.

Independent DPM v3 qualification checks the precise manifest and lock preimages (entry then sorted flat auxiliaries concatenated with one LF), cross-file execution and test discovery, no-clobber build and lock publication, stale lock after auxiliary edit, failing auxiliary test, exact predecessor v2 bytes, duplicate/missing/unsorted/unsafe module names, independent source parse boundaries, auxiliary main rejection, symlink rejection, and seven/eight module limit. Every test uses trusted scratch files; no external access or dependency execution.

The report pins exact compiler SHA256 hashes and separates finite differential observations from named group assertions. It does not claim general equivalence, arbitrary C/Rust semantics, OS isolation or machine-code verification.

Optional independent typed-i64 neutral checker witness gate: `python3 tools/genesis/qa/acceptance27_l4.py --dur PATH --report NEW_JSON`. It tests twelve actual source-replay neutral identity pairs and two direct canonical `const -1` wire pairs on 49 signed boundary inputs each, including exact first division trap categories, and four checker-UNKNOWN pairs with concrete counterexamples that change returned value or first arithmetic trap. The wire-only pairs do not claim source replay, and finite observations are not the checker's full-domain scope proof.

For subsequent regressions against a reference that already supports signed C/Rust source import and DPM v3, pass `--reference-supports-signed-and-dpm3`. It compares previous signed original source-import output, exact wire/VM/Morph bytes, and exact DPM v3 lock/build/test/run/check results for an independently constructed identical project in a separate scratch location. Historical Phase30 runs against Phase29 keep the original no-flag refusal mode.

For candidates with newly admitted literal-only Rust division/remainder/shift operations, pass `--candidate-supports-static-rust`. The two formerly refused static Rust fixtures become explicit positive native Rust + source/IR/recovered VM tests; all dynamic and C refusal fixtures remain unchanged. The prior reference must refuse those two unless `--reference-supports-static-rust` is explicitly supplied, in which case exact prior import/wire/VM/Morph bytes are compared instead. Phase31 uses `--reference-supports-signed-and-dpm3 --candidate-supports-static-rust` when the Rust static lane is included.
