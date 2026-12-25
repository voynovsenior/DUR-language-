# Checked signed conditional arithmetic machine leaves (Phase71)

Additional scoped L5 profiles:
* `arm64-i64-checked-cond`: actual LLVM19.1.7 ARM64 Mach-O;
* `x86-i64-checked-cond`: actual LLVM19.1.7 System V x86-64 ELF.

Three exact canonical IR8 signed i64 pure leaf shapes (with trivial main,
and only these shapes in other inventory entries):
* a<0 selects a+b, otherwise a-b;
* a<0 selects a-b, otherwise a+b;
* a<b selects a+b, otherwise a-b.

The established strict object parsers verify exact complete symbol inventory,
nonoverlapping ranges/sizes, section flags/metadata, no text relocations and
canonical unwind relocation layout. Every selected symbol byte/word must
match the complete actual LLVM19 template. Separately decode the actual
instructions, register operands, condition flags, branch destinations and
exact ABI output store. ARM sign selection is TBNZ X0,#63, x64 TEST RDI,RDI +
JS. ARM uses ADDS/SUBS and B.VC; x64 ADD/SUB and JNO/JO. For signed a<b,
LLVM instead computes SUBS X8,X0,X1 (ARM) or copies RDI to RAX and subtracts
RSI (x64), then B.GE/JGE reads signed order from that subtraction's N/SF and
V/OF flags. If the add arm is chosen, earlier subtraction overflow is
unobservable and overwritten with selected add flags; if the subtract arm
is chosen, its already computed value/overflow flag is reused. The selected
overflow alone leads to status1/no-store. Both success paths return status0
and exactly one store to the original ABI output pointer.

Symbolic path walker tracks expressions, sign/overflow/order flag provenance,
executed arithmetic operations, guard predicates, output status and stores.
The x64 backward branch to common trap is accepted only because all branch
targets are within instruction boundaries and every symbolic path is acyclic;
revisiting any instruction on an active path rejects the leaf. The walker
covers the complete selected instruction extent. Its four paths must match
the source-derived branch and selected overflow outcomes independently of
the byte template. The signed-compare profile explicitly accounts for the
speculative subtraction on the selected add path without asserting a trap
from unselected arithmetic.

Independent pinned Z3 lemmas prove over all 64-bit inputs: signed ADD/SUB
overflow sign formulas agree with 65-bit widened reference; each low word
equals the widened reference low bits; sign bit equals signed negativity;
SUB signed-order N xor V equals widened difference sign; widened difference
sign equals signed a<b. Seven concrete-width lemmas UNSAT. Two additional
abstract selected-arm theorems (both arm orders) are UNSAT under the proven
predicate/overflow/value identities, permitting the unselected overflow
flag to have either value. This composition establishes selected-arm outcome
equivalence; the initial monolithic SMT query exceeded timeout and returned
UNKNOWN, discarded rather than called a proof.

Actual fixture objects from pinned LLVM19.1.7:
* ARM Mach-O SHA-256 `626b22455b897428f623d6e8715601b6a988b0f9fb8f8e9a2d8506a44a600ef0`
* x64 ELF SHA-256 `26f44bfa827ff957d17574200ba573210df56d4a391414328fc15f69cf9e536f`

Tests regenerate both exact objects from actual source and canonical IR,
check unified scoped L5 reports, reject 1,848 single-bit selected mutations,
and reject valid sign/order/overflow polarity changes, stale flag provenance
and cyclic branch destinations even when the byte template layer is mocked
successful. Every truncated object and malformed IR profile is refused.
243 actual native Linux x64 and original pinned DUR VM comparisons against
independent signed integer arithmetic include all four selected-arm success/
failure cases per function and the case MIN<1 with speculative subtraction
overflow but valid selected addition. A canary confirms no result writes on
trap. Valid platform return address/stack, writable aligned output disjoint
from code/live stack, and architecture semantics are assumptions.
No native ARM execution, source lowering, linked code, unwind semantics,
other symbols, fuel/trace, general machine proof, or certificate is claimed.
