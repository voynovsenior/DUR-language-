# ADR 0227: original ranges for rejected local declarations

When a written local binding is rejected by ordinary binding validation,
the primary diagnostic covers the identifier being declared. For a
duplicate in the same scope, it covers the second declaration rather
than the original one. This includes constants, inferred locals,
deferred owners and the written range-loop binding.

Compiler-generated loop bindings do not get a fabricated range.
Errors in an initializer still take precedence and keep their original
ranges. Scoping, diagnostics codes, evaluation and accepted programs
are unchanged. Byte offsets refer to the current source snapshot.
