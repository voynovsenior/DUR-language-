# Phase34 fixed scalar local arrays finite qualification

```sh
python3 tools/genesis/qa/acceptance31.py --dur /path/new/dur-genesis \
  --reference /path/phase33/dur-genesis --rustc /path/rustc --go /path/go \
  --report fixed-array-report.json
python3 -m unittest discover -s tools/genesis/qa -p 'test_acceptance31.py'
```

The independent checked integer/Bool oracle covers signed boundaries,
arithmetic traps, all named array initializers in written order even when
unused, multiple independent arrays and earlier array projections, terminal
lazy guards, and scalar calls. Source, canonical IR8, independent handwritten
scalar monomorph and recovered source are executed on the full finite grid.
Actual C, Rust, CPython and Go exports execute a bounded representative
subset. Native arithmetic failures are collapsed, not claimed to have the VM's
specific trap category. All VM paths agree on before-op trace and fuel, and
source/IR reports are identical. A deliberate array initializer permutation is
tested against separately computed changed results. This is finite evidence,
not a formal proof.

Tests require integer and Bool lengths 1/64 admitted and 65 refused,
invalid/dynamic/computed/subscript bounds, mixed tuple/record/generic module
refusals, no whole-value copy or ABI, generated-name collision refusal,
immutable scalar slots, and repeated projection not repeating initializer
call. Four distinct first-trap tests establish unused element evaluation
order. Previous flat/nested tuple, scalar and record canonical artifacts must
stay byte-identical across stationary prior/candidate tools.

Previous Phase33 gates may use a Phase33 reference rather than the older
historical Phase32:

```sh
python3 tools/genesis/qa/acceptance30.py --dur /path/new/dur-genesis \
  --reference /path/phase33/dur-genesis --reference-supports-records \
  --rustc /path/rustc --go /path/go --report old-record-regression.json
python3 tools/genesis/qa/acceptance30_c.py --dur /path/new/dur-genesis \
  --reference /path/phase33/dur-genesis --reference-supports-known-c \
  --rustc /path/rustc --go /path/go --report old-c-regression.json
```

These explicit flags compare already-supported source/IR/export bytes;
without flags historical prior refusal behavior remains unchanged. No general
array ABI, runtime dynamic index, heap, mutation, references, or native array
memory proof is asserted.

## Python static exact-domain witness import

```sh
python3 tools/genesis/qa/acceptance31_python.py --dur /path/new/dur-genesis \
  --reference /path/phase33/dur-genesis --rustc /path/rustc --go /path/go \
  --report python-witness-report.json
```

Actual isolated CPython executes original trusted annotated source, while the
independent signed i64 oracle checks the imported source, canonical IR8,
recovered source and representative C/Rust/Go/CPython exports. For floor
division and remainder, both operands must be proven, divisor nonzero, no
MIN/-1, and either same-sign or exact division; mixed-sign nonexact inputs
are refused because Python and DUR differ. Known integer locals propagate
only from prior explicit immutable values, and retained scalar Bind/Local
operations are checked. Known signed shifts use count 0..63, mathematically
representable left shift and signed arithmetic right. Unknown parameter or
call results, conversion and dynamic arithmetic remain refusals. Mutant
operator changes are deliberately confined to portable exact domain.

Future already-supporting baselines can opt in to
`--reference-supports-known-python` for exact reference source/wire checks;
the Phase33 reference must reject the new lane without this flag.

## Pinned DPM verify/run authority boundary (POSIX host)

```sh
python3 tools/genesis/qa/acceptance31_project.py --dur /path/new/dur-genesis \
  --reference /path/phase33/dur-genesis --report project-authority-report.json
```

This separate black-box CLI test creates synthetic projects in a temporary
directory, computes the external lock SHA independently, verifies artifact
and authority fields, and checks that verification never executes. An array
DPM2, cross-file DPM3, a regenerated lock with changed helper and an
arithmetic-trapping project exercise actual verified execution against the
reported static bound. The previous trusted SHA refuses a newly rebuilt but
internally consistent project; explicit changed authority is required.
Missing/modified artifacts, source/manifest/lock/IR symlinks, root symlink,
malformed pin/budget and budget below bound all refuse without writing.
Every eligible call snapshots file bytes and symlink targets before/after.
The test requires POSIX symlink support; SHA identity is not authentication,
OS isolation, source proof, or a claim that arbitrary programs are safe.
