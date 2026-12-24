# C11 source-only conditional Morph slice (experimental)

The typed source fragment admits nonterminal `if/else` with assignment-only
arms on explicitly initialized non-const scalar root locals:

```c
#include <stdint.h>
#include <stdbool.h>
int64_t choose(bool a) {
    int64_t x=INT64_C(40);
    if(a){x+=INT64_C(2);}else{x=INT64_C(42);}
    x*=INT64_C(2);
    return x;
}
int64_t main(void){return choose(true);}
```

As before the int64_t-returning main is a fragment entry, not hosted C's
entrypoint. Both arms must contain at least one root assignment; a single
trailing semicolon after the closed else arm is permitted. Each arm starts
from a fresh pre-branch witness environment. Only exactly equal known i64
facts after both arms survive into the continuation. Unknown or
branch-dependent facts may participate in total signed Int64 bitwise
operations, but overflow-prone arithmetic needs an exact witness.
The existing C arithmetic gate is unchanged: overflow, zero divisors,
MIN/-1, nonrepresentable shifts, signed negative left or right shift, and
implicit Bool/Int conversions are rejected, even in statically unselected
arms. Read-only roots must remain const, and both arms' syntactic writes
contribute to the non-const root-use check.

No nested write joins, branch-local declarations, early returns inside
write arms, parameter/const writes, aliases, side effects, arbitrary C,
or uninitialized locals. Existing terminal if return trees keep their
rendering. The actual typed DUR join lowering enforces capture/function
and sequential-join limits. Import never executes C.

```sh
cargo test --locked --test genesis_typed_import_c --test genesis_typed_import_c_mutation --test genesis_typed_import_c_joins -- --include-ignored
python3 tools/genesis/c_join_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The acceptance harness uses trusted C11 fixtures under O0/O2 + UBSan,
imported source/IR/recovered VM, independent oracle, structural recovery,
controlled mutant, representative C/Rust/Go/Python native reexports and
exact prior source/wire checks. This is finite differential testing,
not a formal proof.

For historical acceptance39, opt into `--candidate-supports-c-joins` to
replace the old rejected root write join by an actual result check.
When the reference already supports linear C mutation, also specify
`--reference-supports-mutable-c` to compare exact prior source/wire instead
of requiring a historical refusal. The old linear CLI harness excludes only
this new fixture; this phase's harness includes the old mutation fixture.
