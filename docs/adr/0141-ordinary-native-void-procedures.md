# ADR 0141: ordinary native procedures without a return value

A `void` result has no stored value. A procedure may use `return;` or
fall through. A standalone call requires a `void` callee; it checks
the same argument types, eager evaluation order, borrow rules and
transitive effects as a value-producing call. `void` is not a local
or parameter type and may not be inferred for a binding. Non-void
results cannot be silently discarded by the new statement syntax.

The ordinary verified-native graph represents the procedure result as
unit and admits only the checked discard. It rejects untyped returns or
using unit as another type. The checked AST uses the same Rust unit
behavior. The separate deterministic profile, C ABI and portable VM
do not gain a procedure type through this change.
