# Scoped function headers: draft reconciliation, not a freeze

The umbrella [grammar](../../specifications/GRAMMAR.ebnf) and the scoped
ordinary function contract in [ADR 0020](../adr/0020-scoped-function-modules.md)
do not describe the same language. Neither the broad grammar nor the narrower
compiler is used here as a substitute for approving a stable specification.

| Source production | Scoped ordinary function contract | Consequence |
| --- | --- | --- |
| `module = "module", path, ";"` | An entry opts in with `module app scoped;`. | Grammar omits the very header needed to exercise this profile. Plain entries retain flat linking. |
| `function = { modifier }, …` | Zero or one visibility and zero or one purity modifier, in either order. | The grammar admits invalid repetitions, including contradictory visibility. |
| `modifier = "pub" \| "private" \| "pure" \| "async" \| "deterministic"` | Only `pub`, `private` and `pure` are covered by this witness. | The other two tokens remain separate specification obligations. A profile-selecting CLI flag is not an implementation of a source modifier. |

The test exhausts all 40 prefixes of length zero through three over those
three tokens. Eight prefixes are legal. Every other prefix must fail for
the first repeated slot (purity or visibility), not just for some syntax
error. Each program places the modifiers on a helper in a scoped entry,
leaving the independent ban on exporting `main` out of the result. The
existing [module integration tests](../../tests/scoped_modules.rs) also check
cross-file exports, accessibility and running code. The new review is for
source admission only, not for generated code or transitive effects.

From the repository root, against a compiler built from the revision under review:

    python3 tools/release/scoped_modifier_review215.py --compiler /path/to/dur-next

A change to the umbrella productions causes a review failure so their
mapping can be reconsidered. The intended next specification decision is to
scope or parameterize the umbrella productions, not to drop planned modifiers
or promote this test to a complete module grammar. No stable rule IDs are
allocated here.
