# Sentinel L4 — IR8 ordered immutable local i64 bindings (experimental)

Profile ID: `dur3-l4-ir8-i64-linear-locals-v1`.
Independent bounded **selected-function IR equivalence**, not source-language
semantics, arbitrary optimization, native machine code, ABI, whole program,
resource/fuel/trace or trap/source offset equivalence. Prior L4/L5 profiles
remain unchanged. The separate optional trusted compiler replay establishes
only exact source-to-IR byte provenance, not correctness of source lowering.

## Independent admission

Exact ASCII canonical `DURIR 8 i64-bool-checked`, canonical names/order/spans,
all-i64 signatures, up to 16 ordered parameters and 4096 operations per
function. A selected `main` must be the entire module, nullary as usual; a
selected named function is accompanied only by trivial nullary zero `main`.
The selected function contains 1–128 sequential immutable `bind 0`, `bind 1`,
… rows. Every bind consumes exactly **one complete pure i64 expression**,
and the evaluation operand stack becomes empty before the next expression.
`local k` can access only an already-bound slot (`k < current binding count`),
never a future or currently initializing slot. Each function ends in one
`ret` consuming exactly one final complete expression. Bind/ret are not
arbitrary stack manipulations. Arguments, i64 constants, signed checked
arithmetic, bitwise operations and checked shifts are allowed in expressions.
No Bool, general stack locals, branch, call, join, mutable slot or assignment.
An SSA-like source transformation, if the trusted compiler lowers it to this
admitted form, may be compared as **IR only**; this does not verify its source
mutation semantics or a general SSA optimizer.

## Proof argument

The parser independently splits each input into the ordered list of eager
binding expressions `E0, ..., En-1` and final expression `R` and validates
the positional argument and local indices. The two inputs must have equal
arity and **equal number of bindings**. The proof never deletes, duplicates,
reorders, inlines or substitutes bindings, even those not subsequently read.
Every local read is a leaf referencing the already computed value, not the
expression that computed it. To reuse the existing independent ordered
expression interning/neutral and closed-total-constant evaluator, virtual
leaf IDs 16..143 encode local 0..127, distinct from parameter IDs 0..15;
there is no namespace collision. The new checker never asserts equivalence
between a parameter leaf and local leaf, or replaces local leaf by its known
binding value. The proof serialization transforms virtual leaves back to
`local k` and emits each `bind`/`ret` delimiter. It is a proof normal form,
**not** a new executable DURIR profile.

Inside each expression independently, the prior L4 checked-total-constant
and neutral identity rules may rewrite only proven total closed subtrees
or a total operation with a proven identity literal, preserving the other
operand and its evaluation position. A closed operation whose checked result
would trap is not folded, deleted or reordered. The proof does not reassociate,
commute, eliminate multiplication by zero, replace a local by its definition,
or propagate constants across binding boundaries. The same shared arena
interns full ordered structural nodes; exact node IDs establish equality,
not hashes or empirical testing. Repeated edges in an expression still
represent repeated evaluations; interning is a comparison representation,
not CSE or emitted runtime evaluation. Every per-binding expression root
and final return root must match structurally in order; one differing binding
fails closed. Normal form SHA-256 is only an evidence identifier **after**
exact structural equality.

Induction over binding order proves selected behavior for every legal
positional input. Initially the parameter tuples are identical. Assume both
executions reached binding `k`, with exactly equal earlier stored values and
no earlier trap. Because its normalized expression structure is equal and
local indices identify those equal prior values, its evaluation returns the
same i64 or same first arithmetic fault category, by the already established
ordered i64 rules. If fault, both executions terminate here. Otherwise both
bind that same value in slot `k`, preserving the induction hypothesis. After
all bindings, the same argument applies to the terminal return. This retains
ordered eager evaluation even when a value is never read again. It excludes
differences in fuel exhaustion thresholds, trace, source spans/PC, timing,
resource usage and trap location. The positive claim is normal returned i64
or first arithmetic fault category in the abstract checked semantic machine
with adequate execution resources, not unrestricted program equivalence.

## Concrete reproduction

Fixture source/IR pairs in `fixtures/typed-locals-before.{dur,durir}` and
`fixtures/typed-locals-after.{dur,durir}`. Both have four eager bindings, the
before has 26 operations, after 16. The normal form keeps all four bindings
and the division/local order. Exact before rewrites: three right-add-zero,
one closed multiplication fold and one multiply-by-one; after requires none.
Expected proof normal form SHA256:
`6aa6aec54ccb7fda7d873da9dce488e08128521a93a880c5735ac2fe55a90ead`.
Historical fixture source/IR hashes:

* Before source `050c8816e6bcd2a62b57a71bb873d771de77d62da0d851f32dc1e85fa01a6ce8`
* Before IR `87d40ebd1ac360b6e9651c9a2e276e3dd2823c96dfcf0c082105c36e2077fb31`
* After source `766dc4ecb88c01df5e0c6ebd6dde7ad45389bf5f5387d861fdd489a2dcdddce4`
* After IR `07722c5dfc1e82fd0c22f050c6c89e17e247d99cd3e8aa257edd98526c1d4211`
* Trusted fixture-generation compiler snapshot SHA256 `27a7c64611424d034f96e3e3a211037cd28c183a78681e7e9baf20293553cdb8`

```sh
python3 verify_typed_i64_locals.py fixtures/typed-locals-before.durir \
  fixtures/typed-locals-after.durir f --dur "$DUR" \
  --before-source fixtures/typed-locals-before.dur \
  --after-source fixtures/typed-locals-after.dur
GENESIS_SENTINEL_DUR="$DUR" GENESIS_SENTINEL_LLC="$LLC" \
  GENESIS_SENTINEL_CC=/usr/bin/cc python3 -m unittest -v test_verify_typed_i64_locals
```

Without all three optional source flags, either no replay is requested or the
request fails closed. With all flags, use one immutable explicitly trusted
compiler snapshot and replay each source with `typed ir`; both resulting
canonical IR files must match exactly. `VERIFIED_EQUIVALENT` exits 0;
`UNKNOWN` exits 2, and does not assert inequivalence. No old profile fallback.

Evidence: actual compiler typed lowering and exact source replay; 64 real
IR8 VM input pairs where both fixture outcomes match, including arithmetic
faults, and 128 real native x86-64 Linux fixture invocations (two LLVM19
compiled trusted objects, C System V driver checks result/status/no-store and
adjacent canaries) match the VM. Native ABI reports aggregate status only;
first fault category equality is an IR claim, not a native-code certification.
Actual compiler lowered mutant with an unused `x/y` binding then `x+1` before
return. Swapped eager order changes first fault from `division_by_zero` to
`overflow` for `(i64::MAX,0)` and is refused; deleting unused division
changes trapped to returned at `(1,0)` and is refused. Binding deletion,
duplication, reorder, local substitution, unknown/forward/duplicate slot,
noncanonical indices, invalid stack, call/branch/Bool, unsafe and malformed
controls all refused. Deep bounded expression and 128 bindings pass; excess
fails. Seven focused tests passed with all real compiler/native gates enabled.
