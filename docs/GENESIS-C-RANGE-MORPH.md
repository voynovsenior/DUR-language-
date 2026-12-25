# C11 bounded induction import (experimental)
The source-only typed C importer accepts one root-level, half-open, literal-bound
for loop per function. This is not a general C parser, compiler, or C ABI.

```c
#include <stdint.h>
int64_t main(void) {
    int64_t total = INT64_C(0);
    for (int64_t i = INT64_C(1); i < INT64_C(7); i++) {
        total += i;
    }
    total *= INT64_C(2);
    return total;
}
```

Each bound must use INT64_MIN, INT64_MAX, INT64_C(nonnegative decimal) or
-INT64_C(nonnegative decimal). The bound difference is calculated in i128;
zero to 32 actual iterations are supported. Each iteration starts below the
signed end, so the final postincrement is representable even when end is
INT64_MAX. Fresh scoped induction variables may be read, not modified or
used after the loop. The body admits 1–16 assignments to initialized scalar
root variables, not declarations, arbitrary control flow or side effects.

The importer checks each iteration using its exact induction value and the
previous iteration's arithmetic witnesses. Existing C signed-operation
restrictions remain intact. Even an empty body path must pass the syntactic
and conservative arithmetic checker; its temporary facts cannot leak to the
continuation. Unhandled inputs are rejected rather than approximated. DUR's
IR lowerer separately validates the resulting program. This does not certify
the equivalence of arbitrary C programs. Actual original-C checks compile
these fragments as named functions called from a conforming C11 main.

Example: `examples/genesis/import/typed_c_ranges.c`.
Use `dur-genesis typed import-source input.c --from c --out output.dur`.
Run `cargo test --locked --test genesis_typed_import_c_ranges` for the
focused file. The differential test compiles C11 at -O0/-O2 with UBSan,
compares DUR source/IR/recovered executions and selected native C/Rust/Go and
Python re-exports. It also checks the previous supported fixtures byte for
byte against the supplied pinned compiler:
```sh
python3 tools/genesis/c_range_acceptance.py --candidate /path/to/candidate/dur-genesis \
  --baseline /path/to/prior/dur-genesis --rustc /path/to/rustc --go /path/to/go
```
For a reference that already imports conditional writes, use
`tools/genesis/qa/acceptance41_c.py --reference-supports-c-joins`. Its default
still checks that the pre-join reference refuses those inputs.
