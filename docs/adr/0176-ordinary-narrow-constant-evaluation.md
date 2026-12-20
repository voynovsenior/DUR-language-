# ADR 0176: ordinary narrow integer constant evaluation

A declared local const may use the checked signed and unsigned 8-, 16- and
32-bit types. Its lone literal has the declared width. References to preceding
visible constants keep their exact type, including byte/uint8 aliasing.
Narrow arithmetic, comparisons, negation, bitwise operations and shifts
are evaluated with the same width, overflow and zero-division rules as
ordinary runtime expressions. Both branches of a short-circuit expression
are checked for type and constant-subset validity; only the evaluated branch
can trap. This decision does not add general constant functions, implicit
conversions, or support for floating constant types.

The same exact checked contract also applies to ordinary uint64, int128,
uint128 and uint256 constants. Signed division and remainder reject the minimum
divided by negative one. A shift count is checked against its own operand
width and an evaluated left shift must be exactly representable. Neither
ordinary const width changes deterministic-code admission.
