# ADR 0074: Check the published wire contract across two builds

The development compatibility job builds the explicitly selected previous
source commit and the current source commit separately. It checks both
migration directions, not just self-compatibility. A VM from each build
produces DUR0, metered DUR2, DUR3, and D3S1 files which the other build must
consume with the toolchain absent from PATH. The cases pin scalar results,
DUR2 fuel, the DUR3 state encoding, atomic commit, and rollback without
publication. Python independently constructs the expected signed slot bytes.

The default baseline is the checked 2.1.5-dev source revision, not a prior
stable release. Select and verify a release baseline separately when one
exists. Wire compatibility does not certify every CLI diagnostic, linking
interface, installation upgrade or stable release artifact.
