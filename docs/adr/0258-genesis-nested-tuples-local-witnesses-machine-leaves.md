# ADR 0258 — nested local tuples, typed import witnesses, bounded IR8 proof

Status: experimental development, no stable or certified release.

Typed source may explicitly construct an immutable local root tuple with
1..8 fields per tuple node, up to 3 levels and 32 scalar int/Bool leaves.
Only a named initialized root projection path terminating at a scalar leaf
is admitted. The original type and ownership frontend checks the program
before rewriting. A depth-first traversal in written literal order creates
fresh collision-checked scalar immutable bindings, including unused fields.
The root becomes visible after the entire initializer; the ordinary concrete
frontend and unchanged IR8 validator must accept the scalar program. No
aggregate ABI, mutation, whole-value copies, references, heap, inferred tuple
types, general aggregate lowering, nested generic/tuple mixtures or changed
IR wire format are claimed.

Go and Rust source-only typed imports may carry exact i64 value witnesses
from earlier explicit immutable root locals whose initializers already
meet the conservative arithmetic whitelist. The witness is not code
execution nor constant folding: original local references, root binds and
operations are emitted and evaluated exactly once in order. Unknown input
and call results do not become known, all existing source-only restrictions
remain, signed arithmetic must be representable and divisor/count safe.
Go untyped left expressions with typed runtime shift counts are refused
rather than guessing contextual machine-width types. Prior accepted source
and IR bytes are retained.

Sentinel extends two independent, deliberately small proof domains:
opt-in IR8 closed total i64 constant equivalence (L4), and exact selected
all-i64 leaf machine word verification in actual LLVM19-generated baseline
ARM64 Mach-O objects (L5). No certificate for arbitrary IR8, source lowering,
whole programs, linked executables, other architectures, Bool ABI or fuel.
See the explicit semantic arguments and assumptions in the Sentinel proof
notes. Different normal forms or unsupported machine templates remain
unproven; finite tests do not constitute formal proof.

Studio may display a read-only source preview from a verified typed DPM
inventory. Main retains an opaque receipt tied to selected root, version,
exact report and ordered file list; renderer supplies only receipt and
ordinal. Replay actual inventory before and after bounded regular-file
read, compare SHA-256, and invalidate on selection/dirty/changed inventory.
No writes, editor mutation, arbitrary path or assurance of atomic concurrent
filesystem locking.

Acceptance includes old wire compatibility, native imports/exports versus
VM, mutation/negative controls, actual ARM64 object generation and machine
word mutations, actual sandboxed GUI, and package smoke. No stable label.
