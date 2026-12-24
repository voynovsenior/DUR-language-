# L4: exact finite Boolean equivalence (IR8)

Independent `verify_typed_boolean_equivalence.py BEFORE.durir AFTER.durir FUNCTION`
admits only a sorted two-function canonical IR8 module: a selected pure
Bool leaf with 0–8 Bool arguments and a nullary i64 main returning zero.
The selected leaf contains at most 256 instructions including ret,
with only arg, bool, not, eq, ne and terminal ret. All intermediate cells
are Boolean; no memory accesses, arithmetic or calls. It independently
checks stack depth, argument bounds, declared types, exact inventory,
source-span bounds, byte limit and syntax before evaluating.

The domain is finite, exactly 2^n positional tuples. Lexicographic
exhaustion evaluates both independently parsed postfix programs for every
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
