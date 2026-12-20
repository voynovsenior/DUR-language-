# ADR 0177: ordinary finite float and char constants

Ordinary local constants admit finite binary32 and binary64 and Unicode
scalar char. Float operators use native-width rounding and exact ordered
comparisons; positive and negative zero compare equal. Non-finite evaluated
results and division or remainder by zero are diagnosed. An inactive operand
still receives subset and type validation but does not execute arithmetic.
Char constants support exact equality and inequality, not integer arithmetic
or ordering. No conversion, normalization, deterministic floating execution,
or general compile-time function evaluation is added.
