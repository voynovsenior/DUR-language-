# ADR 0037: verify the native deterministic scalar control-flow projection

Historical verification-only stage. See [ADR 0041](0041-verified-scalar-native-emission.md)
for the subsequent deterministic emission path.

The native deterministic admission path lowers each linked int/bool function to
an internal, in-memory projection with numbered local slots, call targets and
basic blocks. An if/while test consumes a boolean; break and continue have
explicit edges. Logical AND and OR branch around the right operand instead of
using an eager binary operation. Return consumes the single declared value.

An independent worklist verifies target bounds, call signatures, operand types,
equal stack shapes at merges (including back-edges), local initialization on
all incoming paths, and no reachable fallthrough. All emitted blocks must be
reachable. Unreachable DUR source is still checked by the existing front end
and whole-program effect scan before projection; it need not produce blocks.
The verifier runs before deterministic CLI check, emission or native build.

This stage records the *types* of constants rather than their concrete values.
It is not a serialized executable, normative gas schedule, borrow verifier,
or proof of equivalence with the Rust emitter (which still consumes the AST).
It does not cover the general native language, DUR2, or freestanding C ABI.
No stable profile, release status or on-disk compatibility claim changes.
