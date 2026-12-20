# ADR 0230: share host dependency builds inside stable specification tests

A stable specification observation may compile standalone hosted fixtures
in batches of at most 16. The exact candidate's existing `build-batch`
command reuses pinned Rust dependencies in one private build directory,
not program outputs. Each fixture still receives its own source directory,
type/lowering precheck, separate executable, fresh run and exact
exit/stdout/stderr assertion. Batch failure, missing output, or any mismatch
fails the observation. The final result ordering remains the tracked order.

Package fixtures still use the package CLI. Toolchain-free acceptance and
rejection, deterministic admission checks and both native-run optimization
profiles are unchanged. This speeds up the existing observation producer;
it does not alter frozen inputs, stable eligibility, review or publication.
