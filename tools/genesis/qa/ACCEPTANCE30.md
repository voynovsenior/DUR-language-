# Phase33 explicit records independent finite qualification

Run the new script against stationary candidate and Phase32 reference binaries:

```sh
python3 tools/genesis/qa/acceptance30.py --dur /path/new/dur-genesis \
  --reference /path/phase32/dur-genesis --rustc /path/rustc --go /path/go \
  --report record-report.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance30.py'
```

The independent mathematical i64/Bool oracle covers signed boundaries, distinct
checked arithmetic traps, record written-field order (not declaration order),
eager unused fields, scalar projections and call results, previous records used
in new field initializers, and lazy terminal guards. The same vector grid is
checked against source, canonical IR8, independent handwritten scalar
monomorph, and recovered source. A bounded representative subset executes
actual exported C, Rust, CPython, Go programs; native traps collapse to
arithmetic failure, not a purported exact trap classification. Exact before-op
trace/fuel shape is compared across VM routes, and complete source/IR reports
are identical. The tested mutation swaps two named field initializers, with
expected changed values computed separately. It is not a formal proof.

Separate checks demonstrate 32/33 declarations, 8/9 fields, prior canonical
flat/nested tuple and scalar artifact bytes, malformed field lists and
projections, invalid mixed tuple/generic modules, no-copy/no-mutation,
record ABI exclusions, generated name collision refusal, and distinct first
error with unused fields. Rejected programs are never passed to native
compilers or executed. No broad memory safety, native record ABI, heap, machine
proof, or universal equivalence claim.

Phase32 gates remain independently reproducible, with explicit reference
support flags when a later candidate is compared to the Phase32 reference
rather than the older historical Phase31:

```sh
python3 tools/genesis/qa/acceptance29.py --dur /path/new/dur-genesis \
  --reference /path/phase32/dur-genesis --reference-supports-nested \
  --rustc /path/rustc --go /path/go --report nested-regression.json
python3 tools/genesis/qa/acceptance29_locals.py --dur /path/new/dur-genesis \
  --reference /path/phase32/dur-genesis --reference-supports-known-locals \
  --rustc /path/rustc --go /path/go --report local-regression.json
```

These flags compare exact already-supported outputs; without flags the
historical Phase31 refusal expectations remain active.

## Portable C11 witness import qualification

```sh
python3 tools/genesis/qa/acceptance30_c.py --dur /path/new/dur-genesis \
  --reference /path/phase32/dur-genesis --rustc /path/rustc --go /path/go \
  --report c-witness-report.json
```

This separate finite domain uses actual UBSan C11 original source and VM
source/IR/recovered, plus representative actual C/Rust/Go/CPython reexports.
Immutable explicit `const int64_t` local witnesses retain scalar Bind/Local and
arithmetic instructions rather than constant-folding them. Negative C shift
operands are excluded from native execution and must instead be cleanly
refused because signed negative left shifts are undefined and negative right
shifts implementation-defined in C11. Count 0..63 and left representability
are checked. Overflow, zero divisor, MIN/-1, unknown parameters/call-return
values, mutation and untyped/malformed input remain refusals. The source mutant
changes safe operators, not the oracle. No broad C semantics, arbitrary
integer promotions, optimization or formal proof claimed.

Previous mixed source-only gate now has explicit C static support options:
```sh
python3 tools/genesis/qa/acceptance27.py --dur /path/new/dur-genesis \
  --reference /path/phase32/dur-genesis --reference-supports-signed-and-dpm3 \
  --candidate-supports-static-rust --reference-supports-static-rust \
  --candidate-supports-static-c --rustc /path/rustc --go /path/go \
  --report mixed-regression.json
```
Only safe former `literal_div` and `literal_shift` C refusals become positive
native UBSan + three VM route checks. Future already-supporting baselines
can add `--reference-supports-static-c` for exact source/wire/output bytes.
