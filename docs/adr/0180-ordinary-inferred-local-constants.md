# ADR 0180: infer the exact type of a local const auto binding

The grammar already admits both const and auto on a local declaration.
The compiler resolves `const auto name = expression;` by checking the
ordinary scalar constant initializer before introducing the name. A bare
integer literal has the default int type and a bare floating literal has
the default float64 type. Already typed constants keep their exact type;
no inferred widening, mixed-width coercion or contextual fallback for a
literal outside int is added. The usual const restrictions apply: local
immutable binding, no calls or runtime reads, evaluated overflow is a
compile-time diagnostic, and inactive operands remain statically checked.
A missing or invalid initializer contributes no binding to later code.

An explicit ordinary numeric const type supplies literal context to the
arithmetic and bitwise operands of its initializer, including parenthesized
subexpressions. Its decimal float32 tokens round directly to binary32. A
typed name keeps its own type; it is not retagged or implicitly converted.
This does not change ordinary runtime expression literal inference.
