# Go source-only conditional Morph slice (experimental)

The admitted typed Go source fragment now accepts nonterminal `if/else` with
assignment-only arms on explicitly typed, initialized root scalar variables.

```go
package main
func choose(a bool) int64 {
    var x int64=40
    if a { x += 2 } else { x = 42 }
    x *= 2
    return x
}
func main() int64 { return choose(true) }
```

The existing fragment ABI uses an int64-returning main; it is not a native
Go executable signature. Both arms must have at least one root assignment.
Local mutability and usage are syntactic unions across the two arms; only
assigned locals are marked mutable in the emitted DUR. Each arm gets the
same pre-branch i64 proof environment. Only exactly equal known i64
witnesses are retained for the continuation. Go signed arithmetic wraps
where DUR traps, so arithmetic requires an exact witness and a representable
result in both branches, including shifts and MIN/-1; dynamic total Int
bitwise operations (including bit-clear `&^=`) remain allowed. Both arms
are conservatively checked regardless of condition. Go semicolon insertion
is preserved: a newline after the then-arm closing brace before `else`
is refused, and a terminator is required before the following statement.

The existing typed DUR lowering enforces expanded function, capture, arm and
sequential join bounds. This profile rejects branch-local declarations,
nested write-joins, early returns in write arms, mutable parameters, unknown
overflow-prone arithmetic, pointers, effects and unsupported syntax. No
arbitrary Go or equivalence proof is claimed. Import itself never executes
Go. The existing terminal conditional and linear read/write output remains
byte-identical for older fixtures tested.

Run `cargo test --locked --test genesis_typed_import_go --test genesis_typed_import_go_joins -- --include-ignored`
with a real Go compiler in PATH. Reproduce the acceptance harness with:

```sh
python3 tools/genesis/go_join_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The harness compares native Go source and imported source/IR/recovered
runtime against an integer oracle, verifies the recovered IR structure,
checks C/Rust/Go/Python native reexports on representative vectors, and
verifies a deliberate mutant and historical source/wire stability. A
rejection must not create output. This is differential testing, not proof.
