# Rust source-only conditional Morph slice (experimental)

The importer now accepts explicit root `let mut x:i64 = ...;` / `bool`
initialized scalar locals followed by a nonterminal statement of the form:

```rust
fn choose(a:bool)->i64 {
    let mut x:i64=40i64;
    if a { x += 2i64; } else { x = 42i64; }
    x *= 2i64;
    x
}
fn main()->i64 { choose(true) }
```

This is the existing fragment ABI, not a Rust executable `main` signature.
Both arms must contain only explicit scalar root assignments and both must
be nonempty; an optional trailing semicolon is accepted. The condition is
a Bool expression in the already-supported pure fragment. Each branch is
analyzed with a fresh copy of the pre-branch exact i64 witnesses. The join
retains a witness only when **both** branches produce the identical known
value. Branch-dependent or unknown values may be used for total bitwise
operations; checked arithmetic requires an exact witness, even if an unsafe
arm appears unreachable. No branch-local declarations, nested assignments,
returns in arms, aliases, mutable parameters, array writes, effects, or
arbitrary Rust are accepted. Bounds are enforced by the existing typed
DUR join lowering (including up to 3 sequential root joins per function,
32 arm statements, 16 captures and module expansion limits). A rejection
does not create an output file.

The existing terminal conditional and linear import output formats remain
unchanged for the six typed Rust example fixtures tested. The input is
not executed by the importer. Native differential tests use separate,
locally compiled reference programs, not during admission.

## Verification

Run the new Rust tests and the independent CLI harness against the previous
compiler and the candidate. The harness compares imported source, encoded
IR, recovered source, and two native Rust overflow-check modes with an
independent seeded integer oracle. It includes a controlled changed-mask
mutant, checks expected divergence, and compares legacy emitted source and
IR byte-for-byte. This is bounded differential testing, not formal proof.

```sh
cargo test --locked --test genesis_typed_import_rust --test genesis_typed_import_rust_joins
python3 tools/genesis/rust_join_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc
```
