# Phase35 bounded linear mutable scalar locals

```sh
python3 tools/genesis/qa/acceptance32.py --dur /path/new/dur-genesis \
  --reference /path/phase34/dur-genesis --rustc /path/rustc --go /path/go \
  --report mutation-report.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance32.py'
```

Independent sequential state model checks every checked i64 compound
assignment, explicit scalar assignment, Bool updates, prior snapshots, multiple
root locals and terminal lazy conditions. The full finite domain executes on
mutable source, canonical IR8, independent immutable scalar monomorph and
recovered source. A bounded representative subset executes actual
C/Rust/Go/CPython exports. Native checked arithmetic failures are collapsed;
VM traps preserve distinct categories. The plus-to-minus mutant is compared
to a separately computed expected changed domain, including changed traps.
No claim of a general mutable memory model or machine proof.

The tests cover overwritten and unused assignments still trapping, RHS
evaluation first and exactly once, immutable snapshots, mutable declaration
without writes, generated local collisions, mutable parameters, assignment in
terminal branches, joins, loops, aliasing, mixed aggregate/generic and
unsupported lazy assignment. Exact before-op trace and fuel, complete
source/wire reports, and prior flat/nested tuple/record/array/scalar artifact
bytes are verified. No heap, mutation through references, aggregate mutation,
loop/join or arbitrary control flow admitted.

## Python explicit tuple source import

```sh
python3 tools/genesis/qa/acceptance32_python.py --dur /path/new/dur-genesis \
  --reference /path/phase34/dur-genesis --rustc /path/rustc --go /path/go \
  --report python-tuple-report.json
```

Actual isolated CPython executes original trusted explicit typed tuple literals,
nested scalar projections, previous tuple values and known projected arithmetic.
Imported typed source, IR8 and recovered source are executed on the full finite
grid, plus representative actual native C/Rust/Go/CPython reexports. Exact
prior Python known-local source and output artifact bytes remain unchanged.
A swapped named tuple initializer mutant changes only the intended selected
values. Tuple scalar type, depth<=3, 1..8 per node, 32 leaves, singleton
comma, direct literal index, no aggregate escapes/copy/signatures/mutation,
unknown arithmetic and malformed/unsafe constructs are checked. Unsafe
refusal inputs are never executed natively.

## Historical gate adaptation

Previous acceptance20 must only reclassify one formerly rejected mutable
Bool root fixture when explicitly enabled. To qualify on a new supporting
compiler, use
`acceptance20.py PATH --reference PRIOR --mutable-root-supported` with
the existing native toolchain options. The historical default still refuses.

Previous acceptance31 now supports explicit
`--reference-supports-arrays` to compare already-admitted exact source/IR
and native export bytes against the Phase34 reference. Previous
acceptance31_python already supports `--reference-supports-known-python`.
Historical earlier reference expectations remain unchanged without flags.

## Portable typed package external authority (POSIX host)

```sh
python3 tools/genesis/qa/acceptance32_package.py --dur /path/new/dur-genesis \
  --reference /path/phase34/dur-genesis --report package-authority-report.json
```

Actual CLI tests create two independent copies each of DPM2 and DPM3,
compute the lock/package SHA independently, parse big-endian framing and
require exact manifest/entry/sorted auxiliary/lock/IR bytes, reproducibility,
and no-clobber publication. Pack/verify/import metadata must report no
execution; only the separately authorized imported IR is executed in a
test fixture. Import publishes only the exact IR, no sources or lock.

Each inner package field is independently corrupted and rehashed, proving a
new outer package SHA cannot bypass inconsistent inner source/lock/IR.
A valid changed helper with stale lock must refuse. A fully valid changed
package refuses the previous external SHA and only succeeds with explicitly
pinned new SHA. Malformed/truncated/oversized/trailing framing, malformed
pins/budgets, source package symlink and destination symlink/no-clobber are
checked via before/after byte snapshots. This is a bounded local authority
test, not cryptographic authentication, sandboxing, or machine proof.
