# ADR 0246 — explicit Boolean literals in the terminal-condition subset

Experimental, no new IR instruction, wire version, representation, or
general Boolean value type. Follow the established DUR lexer/parser and
type checker. Within a terminal if condition only, allow the literal
`true` or `false`, including logical NOT/AND/OR operands. Lower true
to `const 0; const 0; eq; brfalse ...`, and false to
`const 0; const 1; eq; brfalse ...`. Each visited literal decision is
four existing executed operations before the selected arm. NOT changes
continuations; short-circuit ordering and fuel of other decisions unchanged.

Validate both branches and all condition leaves, even when a literal makes
one runtime path unreachable. The old branch-depth, per-function, wire and
expanded call limits remain. Recovery may express literal comparisons as
ordinary nested conditions. No Boolean locals, function results or inputs,
numeric truthiness, implicit Boolean conversions, or general CFG.

Source-only Rust `true/false` and Python `True/False` inside the same
strict subset are admitted; C macro-based Boolean spellings and implicit
integer truthiness remain outside the importer. C source-only arithmetic
remains defined-input only; no new foreign overflow or truthiness promises.
See ADR 0245 for short-circuit semantics and prior compatibility.
