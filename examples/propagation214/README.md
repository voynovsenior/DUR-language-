# Optional measurement with `?`

This two-file package decodes a version-1 sensor frame from fixed, in-memory
bytes. No files or network are accessed by the DUR program.

- `0128`: version 1, raw measurement 40, calibrated result **42**.
- `01`: a valid frame without a measurement. The `Option` form of `?` returns
  `None` from `calibrated`, so the overall outcome is `Ok(None)`.
- `0228`: wrong version. The `Result` form of `?` returns the imported
  validator's `Err(23)` unchanged. The empty frame similarly returns `Err(17)`.

`Option<T>?` unwraps `Some(T)`; `Result<T, E>?` unwraps `Ok(T)`.
On failure it returns from the enclosing function, not merely from the
current block. In this example the final `match` calls make the distinction
between a missing measurement and a validation error observable.

From the checkout root:

```sh
cargo build --locked --bin dur-next
target/debug/dur-next package check examples/propagation214
target/debug/dur-next package run examples/propagation214
```

The check prints `OK`; the native example verifies the exact variants and error codes in the three alternate
cases before printing `42`. The native run needs a host Rust toolchain with
the locked runtime dependencies available. The compiler's check command
does not invoke Cargo or rustc.
