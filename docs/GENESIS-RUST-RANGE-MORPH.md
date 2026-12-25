# Rust source-only bounded ranges (experimental)

The typed Rust fragment accepts canonical signed i64 literal ranges with
scoped immutable induction variables, including sequences of root ranges
and scalar assignment-only joins supported by the Phase48 Core.

```rust
fn sample() -> i64 {
    let mut x: i64 = 0i64;
    for i in 1i64..7i64 { x += i; }
    x * 2i64
}
```

All integer literals use the explicit i64 suffix. The half-open difference
is computed in i128 to avoid bounding overflow, with 0..32 iterations.
The induction name is fresh with respect to the current scalar/array
environment and all function signatures; it is removed afterwards.
Each selected body performs 1..16 root scalar assignments. Arbitrary
iteration values, inclusive ranges, dynamic bounds, break/continue,
nested control, mutable induction, declarations in the body and aliases
are outside this subset. The existing typed Core imposes further module,
expanded-prefix, capture, slot and IR limits.

The importer checks exact local arithmetic witnesses separately for every
selected iteration and preserves the actual expression in emitted DUR.
Dynamic or overflowing signed arithmetic is refused instead of assuming
Rust's debug or release overflow mode. Empty/decreasing loops get a
conservative syntax/type/arithmetic check without leaking speculative
facts. No Rust code is executed during import.

Focused tests and the independent CLI harness exercise signed endpoints,
empty range scope, negative/decreasing limits, exact old source and
wire bytes, structural restoration, both Rust compiler optimization
and overflow checking settings, VM, representative native exports in
four languages and deliberate mutations. These finite tests are not
a proof of complete Rust compatibility.

```sh
cargo test --locked --test genesis_typed_import_rust_ranges
python3 tools/genesis/rust_range_acceptance.py --candidate path/to/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```
