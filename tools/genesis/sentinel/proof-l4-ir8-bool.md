# L4: exact finite Boolean equivalence (IR8)

Independent `verify_typed_boolean_equivalence.py BEFORE.durir AFTER.durir FUNCTION`
admits only a sorted two-function canonical IR8 module: a selected pure
Bool function with 0–8 Bool arguments and a nullary i64 main returning zero.
The selected function contains at most 256 instructions including ret,
with only arg, bool, not, eq, ne, brfalse and terminal ret. All intermediate cells
are Boolean; no memory accesses, arithmetic or calls. It independently
checks stack depth, argument bounds, declared types, exact inventory,
source-span bounds, byte limit and syntax before evaluating.

A terminal tree is canonical depth-first preorder: an expression followed
by either ret (last instruction in its subtree), or an absolute brfalse
target partitioning the remainder into two disjoint nonempty terminal
subtrees. The checker recursively verifies both intervals, including
unreachable arms. Each starts with the empty stack and can terminate only
with exactly one Bool. A branch consumes its single Bool before entering
either arm. Forward targets must stay in the current subtree and may
not land inside an expression or jump past an arm. At most 16 nested
branches are admitted. No loop, call, local, integer or arithmetic
instruction is admitted in the selected function. By induction on the
strictly smaller intervals, every path terminates in one Bool within the
256-operation bound. The interpreter evaluates only the selected arm,
using absolute targets. It has an additional instruction-count guard.

Straight-line accepted comparisons retain the existing
`dur3-l4-ir8-bool-exhaustive-v1` profile and result schema. Comparisons
containing a branch use `dur3-l4-ir8-bool-tree-exhaustive-v2` and explicitly
identify the terminal-tree scope.

The domain is finite, exactly 2^n positional tuples. Lexicographic
exhaustion evaluates both independently parsed Boolean programs for every
tuple, not a random sample. The operations are total Boolean operations;
a verified result establishes the same Boolean result throughout this
**specific** mathematical input domain under unbounded-enough fuel.
A difference yields FAILED with a concrete counterexample. Malformed or
out-of-scope input yields UNSUPPORTED; I/O failures UNKNOWN. SHA-256 binds
both input bytes and result table; hashes are not used in place of
equality. Verify independently by rerunning the simple checker.
Trusted basis: Python's Boolean operations, parser, interpreter and
the specified Boolean semantics. Excludes source lowering, fuel/trace,
calls, memory, OS, machine instructions, wider programs or certification.

## Phase28: immutable root Bool locals (profile v3)

When either selected function contains `bind N` or `local N`, the report uses
`dur3-l4-ir8-bool-locals-exhaustive-v3`, with explicit expanded scope.
A root `bind N` consumes the single expression result and initializes exactly
the next sequential slot (starting at zero); the stack is then empty.
`local N` reads only a previously initialized immutable Bool slot. Each
terminal branch inherits the fixed root slot inventory; no arm may bind,
mutate or read an uninitialized slot, even in unreachable code. The same
arity, operation and branch depth bounds apply (at most 127 total bindings
under 256 operations). All initializer expressions are total Bool operations,
so induction on root binding order establishes a finite immutable Bool
vector for each input tuple. The existing terminal-tree argument applies
with those slots as fixed readable values. Exhaustion therefore establishes
result equivalence for all input tuples in this limited domain. No proof
of general memory safety, native code, fuel equality or whole-program
semantics is implied. Old v1 and v2 report profiles remain unchanged.
