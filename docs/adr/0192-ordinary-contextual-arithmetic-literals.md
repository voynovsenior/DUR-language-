# ADR 0192: contextual literal operands in typed scalar expressions

An explicitly typed local initializer, return, direct local assignment, or
named scalar dereference store supplies its numeric context to literal
operands of its immediate arithmetic expression. Parentheses, unary
operators, and infix arithmetic preserve that context. Already typed values
are not converted. Separate subcontexts such as a function argument or an
index retain their existing rules. A complete, explicitly typed fixed
array literal supplies each element's own numeric context; an untyped
array or a separately typed element is not implicitly converted.

This is ordinary source literal resolution, not implicit conversion.
Unsigned literal contexts reject a minus sign. Binary32 literals are read
directly from their decimal spelling. Runtime operations still obey the
checked width, so narrowing the literal does not remove any arithmetic or
bounds trap. Existing deterministic and ABI profile admissions stay gated.

A direct indexed store into a declared fixed numeric array has the same
element context on its right-hand side, never on its index. Existing
left-to-right evaluation, checked bounds and compound store arithmetic
remain unchanged. This does not resolve literal context through an
untyped path or an inferred binding.
