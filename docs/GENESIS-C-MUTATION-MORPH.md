# C11 source-only linear scalar writes (experimental)

The typed source fragment admits initialized, non-const scalar root locals
with at least one linear assignment:

```c
#include <stdint.h>
int64_t main(void) {
    int64_t x=INT64_C(20);
    const int64_t saved=x;
    x+=INT64_C(22);
    x-=saved;
    x*=INT64_C(2);
    return x;
}
```

As before, an int64_t-returning main is a fragment entry, not a conforming
hosted C entrypoint. Read-only locals must use const; the earlier read-only
profile remains strict. Mutable locations must be explicit, initialized
non-const int64_t or supported _Bool/bool scalar root locals. Same-type
plain assignment and ten integer compound operators are accepted:
`+= -= *= /= %= <<= >>= &= |= ^=`. Compound arithmetic uses the previous
value of the scalar root and the exact existing C witness gate. All
intermediates must be statically representable, division/remainder reject
zero and MIN/-1, signed shifts require a nonnegative left operand and a
count in 0..63, with exact representable left result. Both undefined
negative left shifts and implementation-defined negative right shifts are
refused. Total dynamic Int64 bitwise operations remain allowed. Unknown
values invalidate the witness; an exact reassignment restores it.

Only the closed, pure explicitly typed subset is admitted. No implicit
Bool/Int conversions, plain integer operand literals outside the existing
portable main rule, pointer/alias operations, mutable parameters, const
writes, compound side effects, nested assignments, inc/dec, calls with
effects, branch writes, multiple declarations or uninitialized locals.
Import never invokes a C compiler or executes foreign code.

## Reproduce

```sh
cargo test --locked --test genesis_typed_import_c --test genesis_typed_import_c_mutation -- --include-ignored
python3 tools/genesis/c_mutation_acceptance.py --candidate path/to/candidate/dur-genesis \
  --baseline path/to/previous/dur-genesis --rustc path/to/rustc --go path/to/go
```

The acceptance harness uses trusted locally generated C11 fixtures under
-O0/-O2 and UBSan, three VM paths (source/IR/recovered), controlled mutants,
checked arithmetic edge cases, representative actual C/Rust/Go/Python
reexports, and prior exact source+wire bytes. Rejected programs are not
executed, and no output is produced. These bounded tests are not formal
proof. Historical non-const read-only refusals remain unchanged, so no
historical admission flag is needed.
