# ADR 0191: observe compiler check phases without a backend

The opt-in `check-metrics-json` command returns the same diagnostic report
as `check-json` plus monotonic elapsed nanoseconds for source loading
(including parsing/imports), type checking, and ownership analysis. A phase
not reached is null; a phase that was attempted and failed still has a
duration. Results do not alter program admission, require a Rust toolchain,
invoke code generation or claim a stable performance threshold. Timing
depends on the test machine, load and requested source.
