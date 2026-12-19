# ADR 0133: metered unconditional native loops

An unconditional `loop { ... }` enters its body with a fresh lexical
scope. Continue re-enters it; break exits the nearest loop. Return still
exits the function. An unconditional loop with no syntactic break aimed
at it satisfies the checked no-fallthrough requirement. A possible break
requires a checked continuation; the checker conservatively includes a
break in a syntactically present branch. Nested loop breaks are not exits
of the outer loop.

Executable, verified IR, ownership-flow and C ABI paths retain separate
entry and per-iteration charges. A never-exiting loop traps at the
existing budget rather than blocking its host indefinitely. No extra
host capability, VM instruction or wire change is introduced.
