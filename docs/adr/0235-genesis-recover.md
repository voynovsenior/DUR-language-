# ADR 0235: Recover editable DUR from admitted Genesis IR

The reverse direction in Morph now begins with a validated Genesis IR1/2/3
module, not arbitrary binaries or foreign-language source. Recovery prints
a deterministic, readable, fully parenthesized DUR program. Function and
parameter names are preserved. Immutable local slots receive synthetic
collision-free names; original comments, local names, formatting, purity
modifiers and exact source coordinates cannot be reconstructed. Purity is
implicit in this admitted side-effect-free profile.

Each postfix operation is rebuilt into an equivalent expression tree, each
Bind remains an eager declaration (even if unused), calls preserve argument
order, and the IR3 split is reconstructed as a terminal if/else with two
returns. No arithmetic optimization, constant folding or dead-code removal
is performed. Every generated program is re-lowered through the real checked
DUR frontend and accepted only if function names, parameter names and
instruction sequences match exactly. Source coordinates alone are excluded.
The output is capped at the original 64-KiB source limit and may be rejected
by the actual parser's token/depth limits, even when the input IR itself
is well formed.

Some synthetic, valid wire programs may not be exactly representable in
the checked source subset (e.g. negative literal opcodes other than i64::MIN
if the source parser emits a positive literal and Neg instead). They are
explicitly rejected rather than silently normalizing opcodes. This is
structural round-trip evidence, not general source equivalence, unrestricted
foreign-language import or machine-code decompilation.
