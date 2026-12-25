# Typed Genesis IR8: explicit empty scalar marker constraints
A compile-time-only extension of the two-scalar-parameter profile. Ordinary
generic validation proves the declared constraints before specialization; a
second independent exact membership check verifies each concrete scalar
choice against its direct marker implementation. Empty marker declarations
and their direct Bool/i64 implementations are erased only after all choices
pass. The concrete program passes the existing deterministic checker and IR8
emission. Multiple direct empty obligations per parameter can be checked.
Unrelated markers, non-scalar implementations, inheritance, methods,
associated types/equalities and unresolved/inferred generic type arguments
remain outside this profile. No vtable, dynamic dispatch, arbitrary traits,
ownership theorem or new wire format is claimed.
