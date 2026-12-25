# Go source-only canonical int64 range Morph (experimental)

The typed source fragment admits one bounded classic Go for loop per function:

```go
package main
func main() int64 {
    var x int64=0
    for i:=int64(1); i<int64(7); i++ { x+=i }
    x*=2
    return x
}
```

As before the int64-returning main is a fragment entrance, not a hosted Go
entrypoint. The initializer and exclusive upper bound must be explicit
int64 conversions of canonical signed decimal i64 literals. The condition
must compare the same fresh, scoped induction name with a strict less-than,
and the post must be that name followed by ++. The post cannot wrap: every
executed increment begins below the signed representable upper bound.
Both := and ++ are admitted only in this precise header; other short
declarations, standalone increments/decrements and arbitrary conversions
remain refused. The existing Go semicolon insertion checks apply to the
new ++ token.

The importer emits DUR's existing typed literal for(int i in START..END).
It computes the half-open iteration count in i128 (0..32). The body contains
1..16 assignments to previously initialized explicit scalar root locals.
No induction write, alias, declaration, nested loop, branch body, break,
continue, early return, dynamic bound or effects. The induction name is
scoped and removed after the loop; reads of the induction never count as
uses of any later same-named root. The actual typed DUR lowering enforces
the module loop and body limits.

Every selected iteration receives an exact signed induction witness and its
root witnesses are updated in order. The emitted body is identical across
the proof passes, not constant-folded. Go signed arithmetic wraps while
DUR traps, so unsafe arithmetic or unknown overflow-prone expressions are
refused in any selected iteration. Empty/decreasing loops conservatively
validate their body with an unknown induction and discard speculative
witness changes; total bitwise expressions remain portable. No foreign
source is executed by the importer.

```sh
cargo test --locked --test genesis_typed_import_go --test genesis_typed_import_go_joins --test genesis_typed_import_go_ranges -- --include-ignored
python3 tools/genesis/go_range_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The acceptance harness uses trusted native Go, source/IR/recovered VM,
independent oracle, deliberate mutant, structural recovery, representative
native C/Rust/Go/Python reexports, signed endpoints, empty range and
32 iterations. Prior source and wire bytes are checked exactly. Finite
differential testing is not formal proof. Historical Go conditional
acceptance already provides --reference-supports-go-conditional for
a reference supporting the prior conditional feature. The old Go joins CLI
harness excludes only the new range fixture; the new range harness
includes old fixtures.
