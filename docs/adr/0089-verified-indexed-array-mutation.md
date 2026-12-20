# ADR 0089: validate indexed mutation before its RHS in native IR

Ordinary native IR now lowers indexed assignment for mutable local fixed
scalar arrays that fit the projection cap of ADR 0084. Run the index expression
once, validate the index against the target's length, and only then evaluate
the RHS. For a compound operation, capture the old element immediately after
the bounds check, evaluate the RHS, perform existing checked scalar
arithmetic and store only on success. A zero divisor, overflow or other RHS
trap cannot take priority over an already invalid target index.

The verifier uses an internal checked-offset operand indexed by the exact
local slot. It can only be created from an int by checking an initialized
array local at the start of the operation. Capture and store require that
slot's token; different slots are not interchangeable even for arrays with
the same shape. A token can pass across short-circuit expression branches
only when the incoming operand stacks agree. It cannot be passed to a source
function, stored in a source local, returned, reused for a second mutation,
or kept past the next source statement. A store checks the existing array
element type, consumes the token and ends with an empty operand stack.
Source checking still establishes local mutability; parameters cannot be
updated by the IR.

Rust emission uses the existing checked path (bounds, element value and
element store helpers), with no unsafe indexing and no borrowed array
during RHS evaluation. An offset's internal Rust type is usize; the check
never produces a value outside the fixed 1–64 element array. The new IR
operations have ordinary compile-time instruction charges and do not add
any statement, loop-test or function-entry ticks. Deterministic source
admission and IR still reject arrays. C ABI, freestanding, VM and wire
formats are unchanged. This is bounded IR coverage, not a whole-profile
proof or stable-gate attestation.

Verifier update (2.1.5 draft): source checking establishes whether a local
is mutable, and lowering records that fact for array roots as well as record
roots. Before acquiring, capturing or consuming an indexed-write token, the
verifier checks mutability for that exact slot. An initialized immutable local
of the same array type as a mutable sibling cannot use the sibling's permission.
Ordinary reads, parameter rejection and source-language semantics are unchanged.
