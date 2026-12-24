# Typed terminal lazy Boolean return: independent finite qualification

Run in the trusted checkout with the exact current and preceding compiler binaries:

```sh
python3 tools/genesis/qa/acceptance23.py --dur /path/new/dur-genesis \
  --reference /path/old/dur-genesis --rustc /path/rustc --go /path/go \
  --llvm-bin /path/llvm/bin --report acceptance23.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance23.py'
```

The independent handwritten oracle recursively evaluates source-level lazy truth trees with mathematical signed arithmetic. It predicts value/tag, first arithmetic trap category and function, exact count/order of executed abstract operations and terminal Ret. 1,118 vectors cover complete Boolean input combinations, signed boundaries, selected/skipped arithmetic, first trap ordering, nested condition/return, and direct/called lazy returns. Actual source and canonical IR8 VM reports must match exactly; recovered source must preserve canonical structure, value, and fuel. One-unit-short fuel budgets must trap at the correct bound. A mutant changes `both` from conjunction to disjunction; exactly four original vector indices change (including dependent `cascade`) and no others. Prior IR1–7 wire/VM/Morph bytes and selected previously admitted IR8 wire/export bytes are compared directly with the preceding executable. Refusal tests enforce terminal-only scope and depth bounds.

Actual host C/Rust/CPython/Go/LLVM execution uses the previously qualified `trinity_ir8.py` transport adapters; only generated program entrypoints are replaced with trusted indexed drivers. Their arithmetic-trap status has no finer category than the VM. LLVM host qualification verifies the module, produces a real object, links and runs its typed byte ABI including invalid Bool/no-store-on-failure checks. `--go` and `--llvm-bin` explicitly request optional native lanes; omitting either does not imply it passed. `--skip-native` omits DUR export execution, not foreign original-source tests.

A separate source-only C/Rust lane compares 47 pure Bool vectors per language against the independent oracle, actual compiled foreign original program (only entry declaration renamed), imported typed source VM, canonical IR8, and restored source. It checks deliberate mutant indices and rejects unsupported lazy use in locals, call arguments and equality operands. Source-only foreign fixtures are trusted handwritten source; rejected fixtures are never compiled or executed. The shared `acceptance22.py` adapter constructs the native driver, not the oracle. No general equivalence proof, machine proof, source-only arbitrary-language import, or other-platform claim is made.
