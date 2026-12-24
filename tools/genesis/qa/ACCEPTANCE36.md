# Phase39 independent differential checks

```sh
python3 tools/genesis/qa/acceptance36.py --dur CANDIDATE --reference PHASE38 --rustc RUSTC --go GO --report enum.json
python3 tools/genesis/qa/acceptance36_rust.py --dur CANDIDATE --reference PHASE38 --rustc RUSTC --go GO --report rust-join.json
python3 tools/genesis/qa/acceptance35.py --reference-supports-phase38 --dur CANDIDATE --reference PHASE38 --rustc RUSTC --go GO --report regression.json
python3 -m unittest discover -s tools/genesis/qa -p test_acceptance36.py
```

Six declaration permutations, rotated arm orders, explicit exhaustive
and final wildcard matches, mutable selection on a scalar condition and
each fixed constructor are independently checked against a mathematical
integer oracle. Original source, canonical IR8, recovered scalar source,
exact trace/fuel and selected condition calls are checked. Actual
C/Rust/Go/CPython programs exercise representative signed edge and trap
cases. First-fault ordering and constructor/declaration count limits are
separately exercised. Negative controls deliberately change an arithmetic
return and must yield precisely predicted changes. Outside the documented
subset, exit 1, empty stdout, normal diagnostic and no artifact are required.

The Rust conditional test executes original Rust with checked overflow
enabled and disabled, three VM paths and four actual native exporters.
It checks both-arm known value convergence, unknown bitwise operations,
a different-value witness refusal, and refusal of unsafe/payload-like
unsupported constructs.

Previous Phase38 tests have an explicit reference capability flag to
compare prior source and wire bytes on already-admitted sequential joins
and Go mutation. Historical defaults remain unchanged. No finite
observations are characterized as machine-code proofs or certification.
