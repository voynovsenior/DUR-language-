# ADR 0173: numeric literal context for declared local assignments

A direct assignment to a local binding with an explicit numeric annotation
provides the same context to a lone literal as its initializer. The leaf of
a directly assigned mutable scalar reference supplies its declared numeric
context as well. A directly assigned fixed numeric array literal takes the
element context from the local array annotation. No implicit conversions
of expressions or mixed typed operands are introduced.

The parser keeps lexical shadows, including parameters, range bindings,
match bindings and untyped locals. It uses no inferred, outer shadowed or
unresolved nominal type to retype a literal. The ordinary checker still
owns authority, mutability, exact resulting types, bounds, and lexical
validity. Projected member and element writes, argument inference and
general expression contextualization are outside this tranche.
