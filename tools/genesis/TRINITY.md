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

## Canonical recovery + Python target (IR1–IR3)

```sh
python3 tools/genesis/test_trinity_recovery.py
python3 tools/genesis/trinity_recovery.py --dur target/debug/dur-genesis --report trinity-recovery.json
python3 tools/genesis/trinity_recovery.py --dur target/debug/dur-genesis --negative-control --report trinity-recovery-mutant.json
```

All 4,891 deterministic IR1/2/3 vectors use the original independent source
oracles. Each source module is compiled through C and Rust and executed
natively, and through Python and executed by an actual Python interpreter.
Canonical recovery from the IR and verified C/Rust imports each produce DUR
that is lowered again and independently compared structurally (only source
span numbers are discarded), re-exported to Python, and actually executed
against the original oracle. Source-versus-IR direct exports must match.
Edited canonical target bytes, a mismatched valid sidecar, and malformed IR
must all fail without writing a recovered file.

This suite checks metadata-backed own exports, **not** arbitrary C/Rust
import or machine code decompilation. The Python runner executes only
fresh outputs generated from its fixed fixture corpus. No DVM results
are claimed for IR2/3. Negative controls mutate source while keeping the
reference unchanged, so the resulting report should fail.

## Genesis reference VM

```sh
python3 tools/genesis/test_trinity_vm.py
python3 tools/genesis/trinity_vm.py --dur target/debug/dur-genesis --report trinity-vm.json
python3 tools/genesis/trinity_vm.py --dur target/debug/dur-genesis --negative-control --report trinity-vm-mutant.json
```

The same frozen independent 4,891-vector source oracles now compare the actual
Genesis VM operating on canonical IR1/2/3. Each vector invokes the CLI with
explicit exact i64 arguments; decimal results and typed traps are checked.
Additional probes assert exact fuel boundaries, determinism of traces, bounded
prefix truncation, avoiding an unselected overflowing helper, and a selected
helper's trap location. The existing DUR2 VM remains a separate profile.
The new VM is not a formal verifier, consensus engine, or native machine
interpreter, and its finite trace prefix does not imply full reversible state.

## Source-only Morph import

```sh
python3 tools/genesis/test_trinity_import.py
python3 tools/genesis/trinity_import.py --dur target/debug/dur-genesis --report trinity-import.json
python3 tools/genesis/trinity_import.py --dur target/debug/dur-genesis --negative-control --report trinity-import-mutant.json
```

Manually authored bounded C and checked Rust fixture modules contain no DUR
metadata. Independent source expression trees cover arithmetic, locals,
acyclic calls, signed conditions and lazy branches. Each module is imported
into editable DUR and lowered to IR; Genesis VM executes every input.
The same imported IR is compiled and executed through Morph C/Rust/Python
exports as separate observations. Source mutants are intentionally legal
edits, so admission succeeds but the original reference identifies behavioral
differences. Unsupported constructs are rejected without output.

C signed overflow is undefined in original C; DUR deliberately provides a
checked interpretation here, rather than asserting native C equivalence for
overflowing inputs. This suite is finite testing of the admitted source-only
subset, not universal import.

## Phase 7: IR4 nested terminal branches

    python3 tools/genesis/test_trinity_ir4.py
    python3 tools/genesis/trinity_ir4.py --dur target/debug/dur-genesis --report ir4.json
    python3 tools/genesis/trinity_ir4.py --dur target/debug/dur-genesis --negative-control --report ir4-mutant.json

The fixture nests decisions in both arms, calls a nested function inside a
condition and distinguishes unselected arithmetic traps from selected ones.
The hand-written checked Python oracle does not parse DUR, emitted code or IR.
The nine edge values include signed i64 extrema and the last safe and first
unsafe square magnitudes. Two unary and three binary functions produce 261
input vectors. Seven observations per vector cover the DUR VM, actual C/Rust/
Python exports, VM execution after standalone C and Rust source import, and
VM execution of recovered DUR. All three source routes also compare recovered
IR structurally (source spans excepted). The negative control flips only an
inner branch and must disagree at exactly 36 known vectors per observation.
It is a successful harness test only when all seven routes detect that exact
set. The two original foreign-language inputs are fixtures, not arbitrary
external binaries; the suite does not claim C equivalence for signed
overflow. A finite match is not a proof or certification.

## Phase 8: IR5 checked integer division and remainder

    python3 tools/genesis/test_trinity_ir5.py
    python3 tools/genesis/trinity_ir5.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report ir5.json
    python3 tools/genesis/trinity_ir5.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report ir5-mutant.json

The independent checked oracle calculates truncation toward zero with
unsigned magnitude division and computes remainder from the reconstruction
identity, checking both zero denominators and MIN/-1 before either operation.
Six functions exercise all 121 pairs of eleven signed edge inputs (726
vectors), including exact VM first-error ordering, calls and lazy nested
branches. Eight paths compare the DUR VM, compiled C and Rust exports,
executed Python exports, locally linked LLVM host object (including status
and unchanged output on failure), VM after C and Rust source-only imports,
and VM after recovery. C/Rust/Python/LLVM arithmetic failure is deliberately
collapsed to one status, unlike VM which must distinguish division by zero
from overflow. The three source routes also compare recovered IR structurally,
ignoring only source spans. The mutant actually replaces the quotient
function in every source language with floor division, preserving traps.
It must disagree exactly on nonintegral opposite-sign quotients, including
the dependent calling function. Original C expressions are not executed
on undefined signed division/remainder inputs. This suite is finite testing,
not a formal equivalence proof; LLVM execution is for the host only.

## IR6: signed 64-bit bitwise differential corpus

    python3 tools/genesis/test_trinity_ir6.py
    python3 tools/genesis/trinity_ir6.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report ir6.json
    python3 tools/genesis/trinity_ir6.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report ir6-mutant.json

The oracle calculates all 64 binary digits by integer division/remainder and
truth-table arithmetic, interpreting the unsigned reconstruction as signed;
it does not use native bitwise operators or parse emitted code/IR. Ten
functions cover eleven signed edge inputs (1,100 distinct function/input
vectors), including complementary bit patterns, nested composition, calls,
locals, signed comparisons, lazy branches, eager checked arithmetic traps,
and first-error ordering. The eight default paths are the DUR reference VM,
compiled C/Rust exports, executed Python exports, linked LLVM host object,
and VM execution after direct recovery and canonical C/Rust imports.
The three recovery/import paths also compare structurally re-lowered IR,
ignoring source spans only. LLVM requires status 1 and unchanged output on
any arithmetic failure. Like earlier phases, C/Rust/Python/LLVM arithmetic
failure is collapsed to one status while Genesis VM distinguishes trap kinds.
The negative control replaces only one xor function with or (propagating to
its caller), and all observations must match the independent altered oracle
exactly as well as differing from the original on the expected vectors.

Use `--source-only` when the candidate supports metadata-free bitwise C and
Rust imports; this requires two additional independent import/VM routes.
Those fixed foreign-language fragments are never run directly on undefined
signed division/overflow inputs. The default does not claim source-only
bitwise import. All results are finite differential observations, not a
formal proof or machine certification. LLVM execution covers the current host.

## Python source-only lane (representable signed bitwise subset)

    python3 tools/genesis/test_trinity_python_source.py
    python3 tools/genesis/trinity_python_source.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report python-source.json
    python3 tools/genesis/trinity_python_source.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report python-source-mutant.json

The original Python fixture contains no DUR metadata, has exact `int` annotated
parameters/results, a root local, signed i64 literal, earlier function call
and nested terminal comparisons. It uses only bounded signed bitwise
operations (&, |, ^, ~); it intentionally excludes Python unbounded
arithmetic and floor division. Native Python source results are compared with
the independent two's-complement digit oracle and imported IR6 execution.
Nine functions yield 869 distinct function/input vectors. Seven observations
per vector are: exact input Python executed in an isolated Python subprocess,
imported DUR VM, compiled C and Rust exports of imported IR, executed Python
export, linked native LLVM host object and recovered VM. Structural recovery
ignores source spans only. No arbitrary external Python input is executed by
this harness: it generates only fixed trusted fixtures. A deliberate xor-to-or
edit must yield exactly 164 deviations per route and the independently
calculated alternative result; this is not a language-wide equivalence proof.

The lane can also be requested on the existing IR6 driver by
`--source-only --python-source-only`. The latter flag adds a separately
reported `python_source_lane` object; prior IR6 report fields and the C/Rust
`--source-only` gate are unchanged. Keep vector/observation counts separate
when reporting since some test input sets overlap.

## IR7: checked signed shifts

    python3 tools/genesis/test_trinity_ir7.py
    python3 tools/genesis/trinity_ir7.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report ir7.json
    python3 tools/genesis/trinity_ir7.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report ir7-mutant.json

The oracle checks the count is between 0 and 63, multiplies by a positive
power of two for signed checked left shift, and uses mathematical floor
division for signed arithmetic right shift. It does not evaluate target shift
instructions. Eight functions cover all 64 valid counts and six extreme
invalid counts for each of seven direct signed edge inputs, plus six
composition functions over eleven signed values and twelve counts. This
produces 1,772 distinct function/input vectors: 1,089 values, 374 overflow,
288 invalid shift, and 21 division-by-zero outcomes. Selected arithmetic
failure, first-error eager operand evaluation and lazy nested branches are
included.

Eight default observations per vector cover the reference VM, actual C,
Rust and Python exports, linked LLVM host object and VM execution after
direct recovery and canonical C/Rust imports. Structural recovery ignores
only source spans. LLVM failure must have status 1 and leave output untouched;
C/Rust/Python/LLVM arithmetic failures collapse to a single status, but the
VM must distinguish the three trap kinds. The deliberate semantic mutant
changes one arithmetic-right function to a logical-right implementation
for valid nonzero counts, preserving the original count trap and count-zero
identity. This affects the function and its caller on 224 specific vectors.
Each observation must match the independent altered oracle exactly, with no
unexpected disparities. No native arbitrary source or unverified file is
executed by the suite; only fixed trusted fixtures are used.

When LLVM tools or a supported native host are absent, pass
`--without-llvm` explicitly. The report marks `llvm_requested:false` and
contains seven, not eight execution paths. Neither this limited test nor the
default finite corpus is a formal proof or machine certification. IR1–6
preservation is covered by the separate existing regression suites.

## Terminal short-circuit conditions: existing IR4–7 wire

    python3 tools/genesis/test_trinity_short_circuit.py
    python3 tools/genesis/trinity_short_circuit.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report short-circuit.json
    python3 tools/genesis/trinity_short_circuit.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report short-circuit-mutant.json

The independent source semantic oracle evaluates only selected comparisons:
`&&`, `||` and `!` themselves have no fuel charge. Each evaluated comparison
charges operand evaluation in order, one comparison and one terminal branch;
the chosen return charges its expression and terminal return. A function
without branches has the existing implicit return. Direct calls and immutable
locals also count their existing operations. Fourteen two-argument functions
over eleven signed edge inputs yield 1,694 function/input vectors. Expected
results include 1,484 values, 82 invalid shift, 67 overflow and 61 zero-divisor
traps. Short-circuit skips trap-prone calls, division and shifts; evaluated
operands preserve their first-error order.

Eight default paths are reference VM, actual C/Rust/Python exports, linked
LLVM host object and VM after recovery/canonical C/Rust imports. All four VM
routes independently compare full fuel totals. Nine targeted VM probes compare
trace operation families and exact budget, one-short budget, and truncated
trace prefix. Structural re-lowering compares three recovered/imported wires
apart from spans. A separately handwritten ordinary terminal tree must match
the pure logical source's canonical IR4 structure; mixed arithmetic fixtures
remain IR7. No IR8 wire feature is assumed or required.

The negative control changes one OR condition into AND; selected truth,
returned values and division/overflow traps must match the independent altered
oracle on every input, including exactly 84 deviating vectors per route.
Native arithmetic failures collapse to a single status; VM retains distinct
trap kinds. The LLVM ABI checks no output store on failure. Use
`--without-llvm` only for an explicitly limited run on a host without the LLVM
tools; the report marks that path absent. This is finite differential coverage
on trusted generated fixtures, not a proof of arbitrary programs or machine
certification.

## Boolean literals in terminal conditions (no new IR)

    python3 tools/genesis/test_trinity_bool_literals.py
    python3 tools/genesis/trinity_bool_literals.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --report bool-literals.json
    python3 tools/genesis/trinity_bool_literals.py --dur target/debug/dur-genesis --llvm-bin /path/to/llvm/bin --negative-control --report bool-literals-mutant.json

The independent condition oracle admits true/false only as condition leaves,
including combinations of signed comparisons, short-circuit and/or and
not. Each literal contributes four charges for the specified canonical
zero-equality comparison and branch. No ordinary integer expression receives
a Bool value. Fourteen two-argument functions over eleven signed edge inputs
provide 1,694 function/input vectors: 1,524 values, 77 invalid shifts,
54 zero-divisor and 39 overflow traps. Skipped calls/branches, eager root
locals, nested literal conditions, and arithmetic on taken paths are included.

Eight default routes compare VM, actual C/Rust/Python exports, linked LLVM
host object, and VM after recovery/canonical C/Rust imports. All four VM
routes independently compare full fuel totals. Ten targeted probes check
exact fuel/trace, one-short budget and bounded trace prefix; they include the
mutated literal itself. Three hand-expanded canonical examples compare true,
false and composed literals against equivalent signed comparisons and assert
IR3/IR4 headers; mixed arithmetic remains IR7. Ten negative inputs attempt
Bool-as-value, Bool parameters/results/locals/arithmetic, Bool comparisons
and integer truthiness, and must fail without output. The mutant flips one
false literal to true, affecting truth/trap selection and the caller at
220 exact vectors per route; every result must match the independent
altered oracle. Prior short-circuit fixture regression is a separate suite.

Pass `--without-llvm` only for an explicitly limited run on a host without
LLVM tools. No source-only foreign Bool API is claimed by this witness
corpus. The results are finite differential tests on controlled fixtures,
not a formal proof or machine certification.

## Metadata-free Rust/Python signed literal shift witnesses

    python3 tools/genesis/test_trinity_foreign_literal_shift.py
    python3 tools/genesis/trinity_foreign_literal_shift.py --dur target/debug/dur-genesis --report literal-shifts.json
    python3 tools/genesis/trinity_foreign_literal_shift.py --dur target/debug/dur-genesis --negative-control --report literal-shifts-mutant.json

The independent mathematical oracle determines each left-shift representability
boundary as `MIN / 2**count` and `floor(MAX / 2**count)`; right shift is floor
division by the positive power of two. It generates 1,144 distinct safe
literal witnesses (440 left, 704 right), covering every valid count 0–63:
representable left extrema and inner neighbors, and eleven right operands
including signed extrema and complementary bit patterns. Twelve batches
contain at most 96 fixture functions plus the entry stub. Every imported
function must retain an actual shift operation and canonical IR7.

For each foreign language (Rust, Python), six routes run: actual original
foreign code, imported VM, real C/Rust/Python exports, recovered VM. The Rust
harness renames only the unused source entry stub (its i64 result is not a
hosted Rust main signature) and appends a printing driver; all tested
function definitions are exactly the importer inputs. Python directly runs
the fixed trusted source under isolated CPython with a printing driver.
All admitted inputs are signed-representable, never unsafe dynamic or
overflowing shift expressions. Both source routes must recover structurally
equal IR (spans excluded), and each batch's Rust and Python imported
structures must match. With `--llvm-bin /path/to/llvm/bin`, two additional
actual host LLVM execution routes are required.

The negative-control variant changes two literal shifts while preserving
admission: `-1 << 63` to `-1 << 62`, and `-7 >> 1` to `-7 >> 2`. Every
route must detect those two exact differences and match the independent
altered value. The separate rejection battery never executes native input:
147 Rust and 147 Python fragments (one value immediately outside each
nonzero-count signed-left boundary in each direction; invalid counts;
dynamic or computed operands; and incompatible integer/Boolean operands)
must fail without publishing output. Two ordinary C shifts must remain
outside the source-only C import subset. These are bounded witnesses, not a
machine-code proof or a guarantee about arbitrary source programs.

## L4 restricted ordered neutral identities: independent finite witnesses

    python3 tools/genesis/test_trinity_ir_equivalence.py
    python3 tools/genesis/trinity_ir_equivalence.py --dur target/debug/dur-genesis --report l4-equivalence.json

The witness harness independently evaluates checked arithmetic, in strict
left-to-right order, and actually lowers/runs original and proposed rewrite
source. Four operand expressions (argument, checked division, checked shift,
and ordered addition/division) are wrapped in each of fourteen mathematically
neutral identities. Fifty-six such source pairs and nine deliberately
unsupported/inequal pairs produce 3,185 distinct function/input vectors per
side over seven signed edge values. All eight standard observations
(before/after VM and actual C/Rust/Python exports) must match the independent
oracle; an optional `--llvm-bin` adds actual host LLVM observations. VM
distinguishes first-trap categories; native exports intentionally collapse
arithmetic failure to one status.

Forty-eight neutral source pairs use exactly the checker's admitted
syntactic reductions. Eight source AND-minus-one cases lower minus one as
`const 1; neg` and must remain UNKNOWN because this narrow checker does not
fold arbitrary unary expressions. The harness separately constructs and
validates direct, canonical `const -1` IR variants for those eight identities,
checks them through the L4 comparer and executes each on the actual VM.
It does not falsely label those manually validated wire cases as proofs of
the source lowering. Nine other source pairs must remain UNKNOWN, even when
some finite observations agree. They include erasing a trapping expression,
unsafe cancellation/reassociation, invalid shift, swapped trap order and
conservatively unsupported commutation/annihilation.

Ten structural/scope negative controls reject branch/call/local expressions,
extra functions, changed arity, malformed wire, header and operand variants.
The source-replay control checks an actual matching source pair, then verifies
a changed source produces no positive proof. Another control demonstrates
that a valid mathematical identity changes VM fuel usage from 3 to 1 and
therefore can change a fuel-limited outcome and trace. The L4 scope explicitly
excludes fuel/trace and trap/source offsets; the independent checker is not a
linked native or whole-program certificate. All empirical observations are
separate finite witnesses, never the basis of a formal claim.
