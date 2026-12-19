# DUR Next 2.1.4-dev: versioned measurement frame

A tiny decoder uses scoped modules, a returned byte loan, and nested
`Result<Option<int>, int>`. The one-byte version marker `01` may be followed
by one unsigned measurement byte; a missing measurement and a malformed
frame are different outcomes. The example verifies both, then returns 42
from the frame `012a`.

Run from the root of the DUR checkout:

```sh
cargo build --locked --bin dur-next
target/debug/dur-next package check examples/gaps214
target/debug/dur-next package run examples/gaps214
```

The check prints `OK`; the native program prints `42`. Use a host Rust
toolchain with the project's locked runtime dependencies available for
`run`. The `check` command itself does not invoke Cargo or rustc.

`lib.codec` exposes the parser and the borrowed view and keeps
`measurement` private. The view borrows the caller's named source and is
used before its owner's move. It does not allocate or retain a new buffer.
The decoder matches both variants of each generic result explicitly.
