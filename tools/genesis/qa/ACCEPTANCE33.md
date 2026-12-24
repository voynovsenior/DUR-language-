# Phase36 bounded nonterminal scalar branch join

Run independently with stationary candidate and Phase35 reference:
```sh
python3 tools/genesis/qa/acceptance33.py --dur PATH --reference PRIOR --rustc RUSTC --go GO --report join-report.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance33.py'
```

Independent sequential state model and independently handwritten terminal
scalar program compare all finite signed/Bool results, checked trap ordering,
one selected mutable arm, old captures and shared continuation. Source,
canonical IR8, recovered source, and independent terminal helper source
execute across the full domain. Actual C/Rust/Go/CPython exports execute a
representative subset. The branch-swap negative control detects intentionally
different values/traps. Native failure categories collapse to arithmetic
trap, not the VM's exact category; independent terminal helper fuel is not
claimed equal because compiler-generated continuation calls have overhead.

Actual VM traces check that only one generated continuation helper runs
(zero on a trapping condition), the condition call runs once, and the
continuation call runs once unless the selected arm traps. Source/wire exact
reports, recovered equivalent before-op traces, and prior scalar, linear
mutable, array, tuple and record artifact bytes are checked. Boundary
captures16/17, prefix/arm/common continuation32/33, module joins8/9 and
expanded functions128/129, malformed/dead arm types, generated-name collision,
nested nonterminal joins, early return, branch declarations, loops, mutable
refs, generic/aggregate/inferred mut and unsupported lazy assignment are
exercised. Finite evidence; no general control-flow or memory semantics;
no machine proof.

The previous linear gate accepts its historical single newly supported join
fixture only with explicit `--candidate-supports-join`. Use
`--reference-supports-linear` when comparing to a Phase35 reference; future
already-supporting reference may explicitly add
`--reference-supports-join`. Without flags the historical refusal checks
remain unchanged.

## DURchain bounded local typed data-state replay (POSIX filesystem)

```sh
python3 tools/genesis/qa/acceptance33_chain.py --dur PATH --reference PRIOR --report chain-report.json
```

Independent Python builds exact DCS1 and DCT1 little-endian canonical binary
frames and domain-separated SHA256 heads without invoking compiler code for
expected state transitions. The checked one-i64 oracle runs two batches
(3 inputs then maximum 64), with a terminal branch where actual gas is smaller
than conservative static gas. Final value 42 and sequence67 arise from
ordered inputs; deterministic replay across separate directories and exact
read-only verification are checked. A static gas budget below the conservative
bound rejects even when lower actual fuel would fit. Three batches trap after
an earlier successful input, sequence no-wrap, independently pinned
contract/state/batch hash mismatch, different valid contract, stale
predecessor, malformed or rehashed framing, tampered next-state head, max
input and gas bounds, symlink inputs/outputs and no-clobber publication with
byte snapshots. No new state file on any rejected replay. No wallet, economic
gas, peer network, distributed consensus, trusted history beyond explicit
pins, signatures or general machine proof.

## Rust fixed-array source-only witness

```sh
python3 tools/genesis/qa/acceptance33_rust.py --dur PATH --reference PRIOR --rustc RUSTC --go GO --report rust-array-report.json
```

Actual self-authored Rust source uses explicit immutable `[i64;N]` and
`[bool;N]` root array literals and canonical nonnegative decimal index
tokens, not ordinary Rust arrays generally. The original source is executed
with overflow checks both on and off, compared to independently computed
values and imported VM source/IR/recovered, plus representative actual
C/Rust/Go/CPython reexports. Safe known projected signed arithmetic, call
results used only in safe scalar operations, prior array projections, lazy
terminal conditions and swapped initializer mutation are evaluated. Exact
prior Rust known-local rendered source and artifacts are checked. Dynamic
or negative/suffixed/ranged/computed indices, invalid lengths and values,
mutation/shadow/alias/copy, nested arrays, parameter/return array ABI,
arithmetic through unknown projected inputs and overflows/traps refuse;
only literal 1..64 shapes are supported. Refused originals never execute.

Prior Phase35 Python tuple and portable package gates may run with
`--reference-supports-tuples` and `--reference-supports-package`. These modes
compare exact prior imported typed source and IR/export bytes, or exact
prior DPM2/DPM3 lock/container bytes and verification reports respectively;
historical refusal-mode defaults remain unchanged.
