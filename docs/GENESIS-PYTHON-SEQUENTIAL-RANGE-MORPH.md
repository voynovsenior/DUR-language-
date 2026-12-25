# Python sequential literal ranges and conditional writes (experimental)

The typed source-only Python importer now permits multiple canonical builtin
range loops and conditional root writes in the same function, with bounds
from the Phase48 Core. The importer still validates each selected iteration
using exact signed-i64 witnesses and checks both sides of nonterminal joins.
It never uses branch-specific facts after a join unless they agree.
Unknown or out-of-range arithmetic, incompatible Python floor division,
dynamic ranges, noncanonical step arguments, nested control, aliases and
other unsupported constructs remain refused.

```python
def main() -> int:
    x: int = 0
    for i in range(1, 3):
        x += i
    if True:
        x += 1
    else:
        x += 1
    for i in range(2, 6):
        x += i
    x *= 2
    x += 6
    return x
```

Python induction variables are function-scoped and retain their previous
values after a loop, unlike the DUR scoped induction variable. Reuse of the
same name is admitted only when every occurrence in the entire function
is in the corresponding canonical header or its own loop body. Reading a
previous index after its loop, between loops, in another loop's header or
body (unless it is that loop's own induction), in a join or continuation,
or rebinding it outside the loop all cause rejection. A same-name empty
loop cannot expose stale bindings. Existing global builtin-range shadow
checks continue to apply.

Each site has 0..32 iterations and 1..16 root scalar writes, with original
and expanded module/branch/slot limits enforced by the typed Core.
The output retains the original operations and sequential control order;
no source is executed during import. Finite tests compare CPython, original
DUR/IR/recovered VM and native C/Rust/Go/Python reexports against an
independent signed integer oracle. Existing source and wire are checked
byte-for-byte; this is not complete Python compatibility or formal proof.
