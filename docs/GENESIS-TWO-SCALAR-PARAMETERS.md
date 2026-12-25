# Typed Genesis IR8: two independent scalar type parameters
The existing typed profile now accepts one or two independently selected
unbounded scalar parameters. Every type parameter must appear directly in
a function input; both original abstract generic validation and concrete
validation remain mandatory. Calls require explicit concrete Bool/i64 type
arguments in declaration order. No dependent/inferred tags, recursion,
trait bounds, aggregate specialization or generic ABI is added.
A single selection retains the original template symbol. Multiple selections
of a two-parameter template use deterministic injective names
`f__genesis_bool_i64`, etc.; the old one-parameter suffixes are unchanged.
All choices are collected before rewriting, including calls inside templates;
generated collisions and the existing 128 concrete-function bound fail closed.
No IR8 wire format changes, and IR1–7 remain separate.
