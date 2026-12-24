# Morph metadata-backed reverse import (experimental)

The first reverse import mode recovers a checked DUR program only from an
**unchanged** canonical Morph C11 or Rust export and its matching canonical
DURIR sidecar. Keep the .durir file when exporting; without it this mode does
not infer DUR from C or Rust. The source must have been emitted by this
compatible Morph renderer: a reformat, line-ending change, comment change,
or manual edit invalidates exact comparison, even if meaning is preserved.

The importer decodes and validates the bounded wire, regenerates target
source, compares every input byte against the regeneration, then reconstructs
and rechecks DUR from the validated IR. It never evaluates or executes the
target file. A mismatch reports the first differing byte (zero based). If
reconstruction cannot represent a valid synthetic IR exactly in DUR source,
it returns an error. Recovered code preserves the supported operations and
signatures, but may have different local names, comments, formatting and
source offsets than the original.

Use the Rust API
`genesis_morph_import::import_verified(target_source, canonical_ir, "c")`
(or target `"rust"`). The result is a checked source string or a diagnostic.

This is not arbitrary reverse translation, native-code decompilation,
cryptographic authentication, general source equivalence, or a full
round-trip of existing foreign projects. Matching attacker-supplied target
and sidecar can also pass if they satisfy the supported language profile;
the comparison alone proves no author identity or original file provenance.
