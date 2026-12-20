# ADR 0176: ordinary narrow integer constant evaluation

A declared local const may use the checked signed and unsigned 8-, 16- and
32-bit types. Its lone literal has the declared width. References to preceding
visible constants keep their exact type, including byte/uint8 aliasing.
Narrow arithmetic, comparisons, negation, bitwise operations and shifts
are evaluated with the same width, overflow and zero-division rules as
ordinary runtime expressions. Both branches of a short-circuit expression
are checked for type and constant-subset validity; only the evaluated branch
can trap. This decision does not add general constant functions, implicit
conversions, or support for wider and floating constant types.
