# Solver-relative L4 typed scalar terminal tree

The separate `dur3-l4-ir8-scalar-terminal-tree-qfbv-z3-v1` profile admits selected pure canonical IR8 trees of i64 and Bool values, at most four typed positional arguments, 128 operations and eight nested branch levels. At least one compared function has a branch; the other may be branchless. Nonselected main, if present, must return zero and take no arguments. Both signatures must agree. Independent parser checks canonical tokens, inventory, stack types and forward absolute branch destinations. Each branch has exactly one Bool operand and two disjoint terminal subtrees, each returning the declared type. No locals, calls, loops, mutation, arrays, effects or arbitrary program execution.

Each expression carries a typed SMT value and checked two-bit arithmetic status. Shared Phase36 arithmetic semantics encode exact signed checked operations; Bool equality, negation, and signed ordering have their ordinary typed meanings. A terminal branch selects a value by its condition and selects the corresponding branch status, unless condition evaluation already trapped. Consequently the non-selected branch cannot introduce an observable arithmetic failure. Ordered operand faults take priority over operation faults. The concrete independent interpreter replicates the same control-flow rule and checks mathematical i64 operations using integer arithmetic, and actual VM witness replay is mandatory for SAT.

The QF_BV query asserts distinct status, or distinct values if both return normally. UNSAT is solver-relative, not a proof certificate. The exact local Linux x86_64 Z3 library/version/hash pin is inherited from Phase36; its official package provenance was not independently reconstructed, and no library is bundled. Worker snapshots and checks the library, re-admits the IR and creates only its own bounded query. Wall time, CPU, address space and output bounded. SAT is a checked counterexample only if the independent concrete evaluator and actual trusted DUR typed VM agree on both outcomes; otherwise UNKNOWN.

```sh
python3 tools/genesis/sentinel/verify_typed_scalar_tree_smt.py \
  tools/genesis/sentinel/fixtures/typed-smt-tree-before.durir \
  tools/genesis/sentinel/fixtures/typed-smt-tree-equivalent.durir \
  --function f --dur ./target/debug/dur-genesis \
  --z3-library /usr/lib/x86_64-linux-gnu/libz3.so.4
```

Exit 0 = solver-relative equivalent; 3 = verified counterexample; 2 = UNKNOWN. Example mutant changes short-circuit order: with x=0, y=0, enabled=false, before returns false but mutant traps division_by_zero. Both exact compiler-generated artifacts were run by actual VM for this witness.

Focused tests cover eight nontrivial equivalent source pairs (including branch inversion, signed comparisons, mixed Bool/int signatures and branchless simplification), eight inequivalent source pairs (lazy evaluation, reordered first trap, invalid shift, Bool outcomes), exact fixture re-lowering and malformed IR/pin/refusal controls. No claims of whole-program, native/source correctness or equality of fuel, tracing, operation/source offsets, or other unsupported effects.

Once both IR inputs have been admitted, their exact SHA-256 digests and selected function are included in the report. For SAT, the validator reads the caller-trusted VM executable once, runs the same snapshot on both inputs and records its SHA-256. This records identity; it does not certify the executable or extend the proof scope. Malformed VM responses fail closed.
