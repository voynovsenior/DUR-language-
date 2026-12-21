# Ordinary legacy IntVec lookup (draft)

### `DUR-INTVEC-LOOKUP`

`try_vec_get(IntVec, int) -> Option<int>` reads the value in the
selected immutable snapshot. The zero-based index must be smaller than
its length; negative, oversized and empty-vector coordinates return
`None`. Neither result allocates a new vector version, changes the
original snapshot, or requires a host capability. The value in a valid
position retains the full signed 64-bit range. At the 4,096-version limit
from [ADR 0006](../adr/0006-dur-1.3-preview.md), both successful and
missing lookups remain available on forked snapshots. A subsequent edit
still traps at the ordinary version limit.

Argument expressions evaluate normally before the call. A trap in
either argument is not recovered by this function. The typed vector's
`vector_get` and the existing trapping legacy `vec_get` are unchanged.
This is an ordinary host operation, not a feature of the deterministic
or C ABI profiles.

Run `python3 tools/release/native_draft215.py --tranche int-vector-lookups
--batch-host --compiler /path/to/dur-next` for the draft checks.
