# Genesis proposal: scalar enum payloads within one local immutable root

Extends Phase39. A concrete nominal enum may have 2–8 variants, each with
0–4 scalar int/bool payloads. For an enum containing any payload, a function
must have scalar boundaries and exactly an explicit immutable root initialized
from a statically named constructor, followed by its exhaustive terminal match.
Each arm has one scalar return; bindings cannot shadow a parameter or root.
Only literal, parameter/binding, ordinary unary/eager binary and user scalar
call expressions are admitted. Erased arms may not contain calls, so nominal
selection cannot silently remove edges from IR8's conservative recursive-call
and expanded-cost checks.
The original unmodified AST is checked by the full ordinary type and ownership
frontend before lowering.

All selected constructor arguments are bound in written order to deterministic,
fresh scalar locals; ignored payloads remain evaluated and can trap. Only the
known selected match arm is lowered, with named pattern bindings substituted
using those locals. The wildcard arm is selected only when no explicit selected
variant arm matches. Original source checks cover every arm. Scalar IR8 checks
the lowered result, with no wire-format or ABI change. Recovery returns equivalent
scalar code, not original enum syntax, and source spans may change on recovery.
This does not support runtime variant choices for payload enums, enum ABI, nested
payloads, references/moves, or generalized Option/Result. Fieldless Phase39
selection remains unchanged. This is a bounded compiler profile, not a proof.
