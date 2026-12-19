# ADR 0170: residual patterns in verified native shallow sums

A shallow ordinary native Option or Result with a typed case followed by a
final wildcard has exactly one residual constructor. The verified control
graph retains a distinct typed edge for it. If that case carries a copied
scalar, a typed discard consumes the precise stack operand; it does not
introduce a user binding or bypass checked moves for affine payloads.
Nonbinding payload patterns of explicitly named shallow cases use the
same verified discard. Wildcard-only matches, larger shape families,
deterministic source and foreign interfaces keep their existing paths.
