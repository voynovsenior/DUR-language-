# ADR 0138: recoverable native fixed-array lookup

`array_get(array, index)` returns `Option<T>` for the element type of a
fixed ordinary native scalar array. Signed invalid coordinates return
`None` and never trap. Both input expressions are evaluated once, in
array-then-index order; their own traps are not suppressed. The operation
does not change trapping index syntax, mutable assignment or loan rules.

The native verified IR's dedicated operation verifies the fixed array
and integer index and constructs the known scalar option type. Checked
AST emission uses the same safe bounds helper, supports ordinary matches
and propagates absence through existing postfix operators. Deterministic
restricted arrays, foreign layouts, and VM wire formats are not expanded.
