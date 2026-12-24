# Phase37 bounded literal range and Rust scalar-mutation witness

```sh
python3 tools/genesis/qa/acceptance34.py --dur PATH --reference PRIOR --rustc RUSTC --go GO --report range-report.json
python3 tools/genesis/qa/acceptance34_rust.py --dur PATH --reference PRIOR --rustc RUSTC --go GO --report rust-mutation-report.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance34.py'
```

The independent checked sequential oracle evaluates half-open bounded literal
ranges, negative and extreme signed bounds, zero/decreasing ranges, maximum
32 iterations, overwritten/trapping assignments, Bool updates and scalar calls.
The same finite cases execute on original source, canonical IR8, handwritten
explicit unroll, recovered source, and representative actual C/Rust/Go/CPython
exports. Scalar operation sequence, exact VM before-op trace/fuel and source/
wire report compare; counts of the ordinary scalar call are verified including
a trap that stops later iterations. Negative induction constants must survive
recovery to exact scalar operations. An early preflight found a negative
induction recovery bug; qualification requires actual repaired source
recovery, not a bypass. Mutant plus→minus independently computes changed
values/traps. Dynamic/computed bounds, >32 iterations, >16 body statements,
>8 module loops, nested/second ranges, unsupported dead bodies, generic or
aggregate mutation, breaks/continues/loops/induction writes refuse. Prior
joins/arrays/records/tuples/scalar/linear canonical artifacts must remain exact.

Rust source-only mutable scalar roots qualify only exact statically known
checked arithmetic; safe dynamic bitwise operations, plain typed assignment,
Bool set, known-witness loss and reestablishment are tested. Original Rust
executes with overflow checks enabled and disabled; imported source/IR/recovered
and representative actual four-language reexports must match the independent
mathematical oracle. Compound operations and immutable SSA slots retained,
unknown/dynamic checked arithmetic, unsafe overflow/zero/MIN/-1/invalid
shift, mixed array, mutable params, branch/loop writes, references, shadowing,
inferred or uninitialized locals, and unsupported Bool lazy RHS refused.
Mutant changes safe operators only. No rejected original is compiled/run.
Prior flags preserve existing tests: acceptance33 `--reference-supports-joins`,
acceptance33_rust `--reference-supports-arrays`, and acceptance33_chain
`--reference-supports-chain` to compare already-supported exact source/IR/
export or canonical replay bytes to Phase36 rather than historical refusal.
Finite evidence only, not universal program or native machine proof.

Two older Rust source-only refusals became valid: the single mutable-root
fixture in acceptance27 and single known-mutable fixture in
acceptance29_locals. Explicit `--candidate-supports-mutable-rust` promotes
only those named fixtures to native and three VM positive tests; future
`--reference-supports-mutable-rust` compares exact previous source/IR.
Without those flags the historical refusal checks remain unchanged.
