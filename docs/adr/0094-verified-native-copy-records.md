# ADR 0094: flat scalar Copy records in ordinary native IR

Ordinary native emission now verifies named records with 1–32 fields of
concrete int, bool or float64. Its copied declaration layout has a nominal
record ID and field IDs with exact element kinds. The subset includes
named literals, field projection, local copy/whole-record assignment, by-value
calls and returns. Nested scalar-only records are covered by ADR 0099. Scalar array fields are covered by ADR 0109. Records with ownership,
references or other fields stay on the existing checked AST. There is no
new field mutation, raw ABI, tuple or equality rule.

Literal field expressions still run left to right in their **written** order,
not in the record's declaration order. The IR records that permutation
and verifies one value of the declared kind for every field, with no
duplicates. Projection checks the input's exact nominal layout; a field
name shared with another layout does not make the record types
interchangeable. Branch payloads, local stores, calls and returns preserve
the nominal ID. Both emitters name the same Rust types/fields, so a by-value
call may cross the existing native emitter boundary without a wrapper.

The existing 512-cell renderer admission cap now adds flat record field
counts to the same explicit slot sum used for arrays. The sum includes
locals and parameters, live incoming block operands, constructed records,
record values read from local slots and record-valued call results.
Above the cap, the checked AST emits that function. Verification charges
the record field count for a constructor or field lookup in addition to
the usual instruction charge. Runtime statement, loop and entry metering
does not change. The cap is structural, not a byte/RSS/elapsed-time guarantee.

Explicit deterministic commands and deterministic IR still reject records.
The C ABI, freestanding backend, VM and wire formats are unchanged. This
is a bounded part of the ordinary native verifier, not stable attestation.
