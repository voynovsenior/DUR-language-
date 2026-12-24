# Trinity: scalar differential checks

From the repository root, with Python 3, a C11 compiler, Rust and Cargo installed:

```sh
cargo build --locked --bin dur-genesis --bin dur
python3 tools/genesis/test_trinity.py
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis \
  --dvm target/debug/dur --report trinity.json
```

Trinity builds one generated DUR source containing 11 pure scalar functions plus a nullary C-style `main`. It converts it twice with the actual CLI, compiles the emitted C11 and Rust with native host toolchains, and calls the exported functions. An independent Python reference evaluates the source expression trees using unbounded integers, checking i64 overflow **at each operation**. With `--dvm`, it also emits independent no-locals DUR2 register bytecode for each test vector and checks it against the frozen `dur2-integer-v1` executable. It does not purport to run transactions or compare blockchain state.

The 1,067 fixtures are deterministic. Variables range over i64 limits, neighbours of the last square fitting in a signed word, and small signed integers. Full Cartesian products are used for binary functions. Of these, 295 expect overflow; e.g., `(x + 1) - 1` at `x = i64::MAX` must trap, not return `x`. The report records the exact source, inputs, expected and actual integer or trap, tool versions and target information. Integers are decimal strings, so JSON consumers cannot lose i64 precision. There are no formal proofs; a passing report claims agreement only for the vectors and host that actually ran.

**Negative control.** The following invocation deliberately changes `x - y` in the DUR program to `y - x`, but keeps the oracle and DVM fixture definitions intact:

```sh
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis \
  --dvm target/debug/dur --negative-control --report trinity-mutant.json
```

Expect exit **1**, `status: mismatch`, concrete diverging cases for both Morph targets and no DVM differences. Normal success is exit **0**. A missing compiler, invalid output, nonzero child process or incomplete execution does not pass (exit **2** if there is no witnessed mismatch). Native Linux results do not imply native Apple Silicon results. For an M5 host, rerun the same commands with the native toolchains installed. LLVM instruction assurance and code location correspondence are separate Sentinel checks, not properties of this report.

## IR2: immutable locals and acyclic calls

Run separately from the original DUR2 VM comparison:

```sh
python3 tools/genesis/test_trinity_ir2.py
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis --ir2 --report trinity-ir2.json
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis --ir2 --negative-control --report trinity-ir2-mutant.json
```

The independent source-tree evaluator executes each binding once, in source order,
and evaluates every argument before the callee, even unused arguments. The IR2
suite tests direct and nested calls, forward/backward declaration order,
repeated locals, unused locals/arguments with overflow, and `square(7) == 49`.
The mutant reverses a call's arguments and reverses the subtraction of a
separate function. Seven malformed programs and four canonical-wire mutations are checked for a normal rejection
with no output file. IR2 results compare actual compiled C and Rust only; no
IR2 DVM support is asserted. Because Morph exposes only the resulting i64 or
overflow tag, this harness does not compare the first trap's machine location.

## IR3: signed comparisons and lazy terminal branches

```sh
python3 tools/genesis/test_trinity_ir3.py
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis --ir3 --report trinity-ir3.json
python3 tools/genesis/trinity.py --dur target/debug/dur-genesis --ir3 --negative-control --report trinity-ir3-mutant.json
```

All six signed comparisons are exercised over identical Cartesian boundary
inputs, including equality, opposite signs and the two i64 extremes. The
source-level oracle evaluates both operands, then only the selected branch.
Cases exercise selected/unselected overflowing calls, comparison operand
overflow, common bindings, and calls to branching functions. Mutants reverse
the signed less-than comparison and swap the return arms of an independent
function. Eleven malformed source/wire cases are checked. DVM is excluded
from this profile; no path completeness or formal proof is claimed.
